"""Run in a fresh Python process with AstrBot on PYTHONPATH and no live accounts."""

import asyncio
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

NAME = "astrbot_plugin_image_generation"


async def run_channels(plugin, ctx, base, hits):
    import importlib

    module = importlib.import_module(plugin.__class__.__module__)
    cfg = plugin.config_manager.export_full_config()
    common = {
        "base_url": base,
        "available_models": ["demo"],
        "capability_options": ["文生图"],
    }
    cfg["api_providers"] = [
        dict(common, __template_key="openai", name="first", api_keys=["local-fixture"]),
        dict(
            common,
            __template_key="custom_http",
            name="backup",
            endpoint="/images",
            payload_json='{"prompt":"{prompt}"}',
        ),
    ]
    cfg["generation"].update(model="first/demo", agent_delivery=True)
    cfg["generation_runtime"].update(
        max_retry_attempts=1, max_concurrent_tasks=2, max_running_generation_tasks=5
    )
    cfg["model_routing"].update(
        enable_cross_channel_retry=True, same_model_sources=["explicit"]
    )
    plugin.config_manager.save_full_config(cfg)
    await plugin.apply_config_update()
    service = module.ImageGenerationServiceImpl(plugin)
    result = await service.submit_generation_task(prompt="local", model="first/demo")
    assert result.get("task_id"), result
    final = await service.wait_generation_result(result["task_id"], timeout_seconds=10)
    assert final["ok"] and len(final["paths"]) == 1, (hits, final)
    assert hits == ["/v1/images/generations", "/images"], hits
    assert Path(final["paths"][0]).is_file()
    tools = {t.name: t for t in ctx.get_llm_tool_manager().func_list}
    assert tools["generate_image"].is_background_task
    return result["task_id"]


async def exercise_tools(plugin, ctx, base):
    from astrbot.core.platform.astr_message_event import AstrMessageEvent
    from astrbot.core.platform.astrbot_message import (
        AstrBotMessage,
        MessageMember,
        MessageType,
    )
    from astrbot.core.platform.platform_metadata import PlatformMetadata
    from data.plugins.astrbot_plugin_image_generation.core.references.avatar import (
        AvatarReference,
    )

    def make_event(uid):
        msg = AstrBotMessage()
        msg.type = MessageType.GROUP_MESSAGE
        msg.group_id = "room"
        msg.message_id = uid
        msg.sender = MessageMember(uid, uid)
        msg.self_id = "bot"
        msg.message = []
        msg.message_str = "demo"
        msg.raw_message = {
            "mentions": [{"member_openid": "MemberB", "avatar": base + "/images"}]
        }
        event = AstrMessageEvent(
            "demo", msg, PlatformMetadata("qq_official", "local", "fixture"), "room"
        )
        event.set_extra("sender_avatar", base + "/images")
        return event

    events = list(map(make_event, ["MemberA", "MemberB"]))
    plugin.image_processor.update_settings(1)
    assert await plugin.image_processor.download_image(base + "/oversized") is None
    for ref in ["sender", "MemberB"]:
        avatar = AvatarReference.resolve(events[0], ref)
        assert (await avatar.fetch(plugin.image_processor)).mime_type == "image/png"
    assert not AvatarReference.resolve(events[0], "memberb").url
    sent = []

    async def capture(origin, chain):
        await asyncio.sleep(0)
        sent.append(origin)
        return True

    ctx.send_message = capture
    tools = {t.name: t for t in ctx.get_llm_tool_manager().func_list}
    from unittest.mock import patch

    from astrbot.core.agent.run_context import ContextWrapper
    from astrbot.core.astr_agent_context import AstrAgentContext
    from astrbot.core.astr_agent_runtime import tool_executor

    wakes = asyncio.Queue()

    async def capture_wakeup(**kwargs):
        wakes.put_nowait(kwargs)

    with patch.object(tool_executor, "wake_main_agent", capture_wakeup):
        ids = set()
        for event in events:
            run = ContextWrapper(
                context=AstrAgentContext(context=ctx, event=event, send_to_user=True)
            )
            ack = [
                r
                async for r in tool_executor.FunctionToolExecutor.execute(
                    tools["generate_image"], run, prompt="local", model="backup/demo"
                )
            ]
            assert len(ack) == 1
            ids.add(ack[0].content[0].text.split("task_id=")[-1])
        received = [await asyncio.wait_for(wakes.get(), 8) for _ in events]
        assert len(ids) == 2 and ids == {r["source_id"] for r in received}
        by_sender = {
            r["source_event"].get_sender_id(): r["tool_result"][1].content[0].text
            for r in received
        }
        replies = [by_sender[e.get_sender_id()] for e in events]
    assert not sent and all("deliver" in s for s in replies), replies
    keys = [s.split()[1] for s in replies]
    assert len(set(keys)) == 2

    async def deliver(event, key):
        return await tools["manage_image_tasks"].call(
            {"event": event}, action="deliver", task=key
        )

    assert "找不到" in await deliver(events[0], keys[1])
    await asyncio.gather(
        *(deliver(e, k) for e, k in zip(events, keys) for _ in range(3))
    )
    assert wakes.empty()
    assert len(sent) == 2, sent
    for k in keys:
        r = plugin.task_manager.get_generation_task(k)
        assert len(r.delivery_receipts) == 1 and r.delivery_receipts[0].state == "sent"
    print("AVATAR AND DELIVERY OK")


async def exercise_resize(plugin, gate):
    import importlib

    module = importlib.import_module(plugin.__class__.__module__)
    service = module.ImageGenerationServiceImpl(plugin)
    limit = plugin.generation_executor.request_semaphore
    gate.enabled = True
    try:
        jobs = await asyncio.gather(
            *(
                service.submit_generation_task(prompt=f"load-{i}", model="backup/demo")
                for i in range(12)
            )
        )
        assert all(j.get("task_id") for j in jobs), jobs
        await asyncio.wait_for(gate.started.wait(), 5)
        assert gate.active == limit.active == 2
        cfg = plugin.config_manager.export_full_config()
        cfg["generation_runtime"]["max_concurrent_tasks"] = 1
        plugin.config_manager.save_full_config(cfg)
        await plugin.apply_config_update()
        assert plugin.generation_executor.request_semaphore is limit
        assert limit.active == 2 and limit.limit == 1
        gate.release.set()
        results = await asyncio.gather(
            *(
                service.wait_generation_result(j["task_id"], timeout_seconds=15)
                for j in jobs
            )
        )
        assert all(r["ok"] for r in results), results
        assert gate.count == 12 and gate.peak_after == 1 and limit.active == 0
        print("RESIZE OK", gate.count)
    finally:
        gate.release.set()
        gate.enabled = False


async def exercise(root: Path):
    import io

    from aiohttp import web
    from PIL import Image

    image = io.BytesIO()
    Image.new("RGB", (32, 32)).save(image, format="PNG")
    gate = SimpleNamespace(
        enabled=False,
        active=0,
        started=asyncio.Event(),
        release=asyncio.Event(),
        count=0,
        peak_after=0,
    )
    hits = []

    async def handle(request):
        hits.append(request.path)
        if gate.enabled:
            gate.active += 1
            gate.count += 1
            try:
                if gate.count == 2:
                    gate.started.set()
                if gate.count > 2:
                    gate.peak_after = max(gate.active, gate.peak_after)
                await gate.release.wait()
                await asyncio.sleep(0.015)
            finally:
                gate.active -= 1
        if request.path != "/images":
            return web.json_response({"error": {"message": "fixture"}}, status=429)
        return web.Response(body=image.getvalue(), content_type="image/png")

    async def oversized(request):
        stream = web.StreamResponse()
        await stream.prepare(request)
        await stream.write(image.getvalue())
        await stream.write(b"x" * 1024 * 1024)
        return stream

    app = web.Application()
    app.router.add_get("/oversized", oversized)
    app.router.add_get("/images", handle)
    app.router.add_post("/{tail:.*}", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    base = f"http://127.0.0.1:{runner.addresses[0][1]}"

    from astrbot.core import resource_settings
    from astrbot.core.db.sqlite import SQLiteDatabase
    from astrbot.core.provider.func_tool_manager import FunctionToolManager
    from astrbot.core.star import command_management, star_manager
    from astrbot.core.star.context import Context
    from astrbot.core.utils.pip_installer import PipInstaller
    from astrbot.core.utils.shared_preferences import SharedPreferences

    db = SQLiteDatabase(str(root / "test.db"))
    await db.initialize()
    prefs = SharedPreferences(db, json_storage_path=root / "old.json")
    star_manager.sp = resource_settings.sp = prefs
    command_management.db_helper = star_manager.db_helper = db
    provider = SimpleNamespace(llm_tools=FunctionToolManager())
    ctx = Context(
        asyncio.Queue(), {}, db, provider, None, None, None, None, None, None, None
    )
    pm = star_manager.PluginManager(ctx, {}, PipInstaller(""))
    try:
        success, msg = await pm.load(specified_dir_name=NAME)
        assert success, msg
        plugin = ctx.get_registered_star(NAME).star_cls
        assert plugin.data_dir.is_relative_to(root)
        print("LOADED", len(ctx.registered_web_apis))
        task_id = await run_channels(plugin, ctx, base, hits)
        count = len(ctx.registered_web_apis)
        success, msg = await pm.reload(NAME)
        assert success, msg
        new = ctx.get_registered_star(NAME)
        assert new.star_cls is not plugin
        assert len(ctx.registered_web_apis) == count
        assert new.star_cls.task_manager.get_generation_task(task_id).result_count == 1
        assert new.star_cls.config_manager.agent_delivery
        assert (
            len([t for t in provider.llm_tools.func_list if t.name == "generate_image"])
            == 1
        )
        await exercise_tools(new.star_cls, ctx, base)
        await exercise_resize(new.star_cls, gate)
        print("HOST SMOKE OK")
    finally:
        active = ctx.get_registered_star(NAME)
        if active and active.star_cls:
            await pm._terminate_plugin(active)
        await runner.cleanup()
        await prefs.close()
        await db.engine.dispose()


def run():
    source = Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as d:
        root = Path(d).resolve()
        os.environ.update(ASTRBOT_ROOT=d, ASTRBOT_RELOAD="0")
        sys.path.insert(0, d)
        target = root / "data" / "plugins" / NAME
        target.mkdir(parents=True)
        (root / "data" / "config").mkdir()
        for folder in ["adapter", "core", "views", "contract"]:
            shutil.copytree(
                source / folder,
                target / folder,
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        for file in [
            "main.py",
            "metadata.yaml",
            "_conf_schema.json",
            "service_protocol.py",
            "requirements.txt",
        ]:
            shutil.copyfile(source / file, target / file)
        asyncio.run(exercise(root))


if __name__ == "__main__":
    run()
