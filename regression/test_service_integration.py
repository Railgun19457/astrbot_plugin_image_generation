"""Exercise the real queue, plugin service, configuration store and command path offline."""

import asyncio
import io
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from astrbot_plugin_image_generation import main
from PIL import Image


def test_service(plugin, monkeypatch):
    async def run():
        image = io.BytesIO()
        Image.new("RGB", (32, 32)).save(image, format="PNG")
        submits = []

        async def handler(req):
            submits.append(await req.json())
            return web.Response(body=image.getvalue(), content_type="image/png")

        app = web.Application()
        app.router.add_post("/images", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        try:
            settings = plugin.config_manager.export_full_config()
            settings["api_providers"][0].update(
                base_url=f"http://127.0.0.1:{runner.addresses[0][1]}",
                endpoint="/images",
                payload_json='{"prompt":"{prompt}","model":"{model}","size":"{size}","width":"{width}","height":"{height}"}',
            )
            settings["api_providers"][0]["model_profiles"]["second"]["sizes"] = [
                "1216x832"
            ]
            settings["prompt_templates"]["preset_templates"][0]["model"] = (
                "provider_a/second"
            )
            plugin.config_manager.save_full_config(settings)
            plugin.config_manager.reload()
            await plugin.initialize()
            api = main.ImageGenerationServiceImpl(plugin)
            assert "provider_a/second" in (await api.list_models())["model_details"]
            scope = "platform:GroupMessage:room"
            identity = {
                "unified_msg_origin": scope,
                "sender_id": "member",
                "group_id": "room",
            }
            result = await api.submit_generation_task(
                prompt="cat", presets=["夜景"], image_count=2, **identity
            )
            assert result["ok"], result
            key = result["task_id"]
            assert (
                await api.wait_generation_result(key, unified_msg_origin="foreign")
            )["code"] == "not_found"
            assert not await api.get_generation_task(key, unified_msg_origin="foreign")
            assert not (
                await api.cancel_generation_task(key, unified_msg_origin="foreign")
            )["ok"]
            final = await api.wait_generation_result(key, timeout_seconds=5)
            assert final["ok"] and len(final["paths"]) == 2, final
            assert all(Path(p).is_file() for p in final["paths"])
            assert (await api.get_generation_task(key))["native_size"] == "1216x832"
            assert all(
                (p["width"], p["height"], p["size"]) == (1216, 832, "1216x832")
                for p in submits
            )
            assert len(submits) == 2 and all(p["model"] == "second" for p in submits)
            record = plugin.task_manager.get_generation_task(key)
            store = plugin.task_manager._generation_store
            restored = store.record_from_dict(store.record_to_dict(record))
            for item in restored.items.values():
                assert [(a.model, a.native_size, a.state) for a in item.attempts] == [
                    ("provider_a/second", "1216x832", "succeeded")
                ]
            assert (
                record.model_locked
                and record.quota_settled
                and len(record.quota_scopes) == 2
            )
            plugin.generation_executor.settle_generation_task_quota_once(
                key, actual_count=2
            )
            assert plugin.usage_manager.get_session_today_usage(scope)["used"] == 2
            assert not (
                await api.submit_generation_task(
                    prompt="cat", image_count=2, **identity
                )
            )["ok"]
            monkeypatch.setattr(
                plugin.safety_auditor,
                "audit_prompt",
                AsyncMock(return_value=(False, "blocked")),
            )
            assert (await api.submit_generation_task(prompt="cat", **identity))[
                "code"
            ] == "prompt_blocked"
            assert len(submits) == 2
        finally:
            await plugin.terminate()
            await runner.cleanup()

    asyncio.run(run())


@pytest.mark.parametrize("changed", [False, True])
def test_restart(plugin, changed):
    async def run():
        import base64

        submitted = []
        polling = asyncio.Event()
        done = asyncio.Event()

        async def handler(req):
            if req.method == "POST":
                submitted.append(1)
                return web.json_response({"id": "job-42"})
            polling.set()
            if not done.is_set():
                return web.json_response({"state": "running", "position": 0})
            image = io.BytesIO()
            Image.new("RGB", (32, 32)).save(image, format="PNG")
            return web.json_response(
                {
                    "state": "success",
                    "image": base64.b64encode(image.getvalue()).decode(),
                }
            )

        app = web.Application()
        app.router.add_post("/jobs", handler)
        app.router.add_get("/jobs/job-42", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        resumed = None
        try:
            settings = plugin.config_manager.export_full_config()
            settings["generation_task_history"].update(
                resume_tasks_on_reload=True, enable_generation_task_history=True
            )
            settings["api_providers"][0].update(
                base_url=f"http://127.0.0.1:{runner.addresses[0][1]}",
                endpoint="/jobs",
                request_mode="async",
                api_keys=["fixture-key"],
                submit_json='{"task_id_path":"id"}',
                poll_json='{"endpoint":"/jobs/{task_id}","status_path":"state","position_path":"position","interval_seconds":0.5}',
                image_result_path="image",
            )
            plugin.config_manager.save_full_config(settings)
            plugin.config_manager.reload()
            await plugin.initialize()
            api = main.ImageGenerationServiceImpl(plugin)
            result = await api.submit_generation_task(prompt="cat", model="anime")
            key = result["task_id"]
            await asyncio.wait_for(polling.wait(), 3)
            await plugin.terminate()
            history = (plugin.data_dir / "generation_tasks.json").read_text(
                encoding="utf8"
            )
            assert "job-42" in history and "fixture-key" not in history
            if changed:
                settings["api_providers"][0]["api_keys"] = ["new-fixture"]
                plugin.config_manager.save_full_config(settings)
            done.set()
            resumed = main.ImageGenerationPlugin(plugin.context, {})
            await resumed.initialize()
            service = main.ImageGenerationServiceImpl(resumed)
            final = await service.wait_generation_result(key, timeout_seconds=4)
            assert final["ok"] == (not changed), final
            if changed:
                assert "核对" in final["message"]
            else:
                assert len(final["paths"]) == 1
                assert (await service.get_generation_task(key))["remote_jobs"]["1"][
                    "stage"
                ] == "success"
            assert len(submitted) == 1
        finally:
            if resumed:
                await resumed.terminate()
            await runner.cleanup()

    asyncio.run(run())


def test_tools(plugin):
    from astrbot_plugin_image_generation.core.llm.tools import ImageModelListTool

    settings = plugin.config_manager.export_full_config()
    provider = settings["api_providers"][0]
    provider["api_keys"] = ["fixture-value"]
    provider["model_profiles"]["second"].update(
        references="optional", description="插画"
    )
    provider["model_cache"] = [{"id": "second", "description": "untrusted text"}]
    plugin.config_manager.save_full_config(settings)
    plugin.config_manager.reload()
    listing = asyncio.run(ImageModelListTool(plugin=plugin).call({}))
    assert "fixture-value" not in listing and "untrusted text" not in listing
    assert plugin.page_api._model_capabilities()["provider_a/second"][
        "supports_image_to_image"
    ]
    assert not plugin.page_api._model_capabilities()["provider_a/first"][
        "supports_image_to_image"
    ]
    assert "动漫" in listing and "插画" in listing
    assert (
        plugin._combined_provider_capabilities() & main.ImageCapability.IMAGE_TO_IMAGE
    )


def test_service_registry(plugin):
    from types import SimpleNamespace

    from astrbot.core.star.plugin_service import (
        PluginServiceRegistry,
        current_plugin_id,
    )

    registry = PluginServiceRegistry()
    owner = SimpleNamespace(
        plugin_id="author/plugin", name="plugin", author="author", services=[]
    )
    token = current_plugin_id.set(owner.plugin_id)
    try:
        with registry._lifecycle(owner):
            registry.provide(
                (main.ImageGenerationService, main.ImageGenerationServiceImpl(plugin))
            )
        assert owner.services == ["image-generation"]
        registry._remove(owner)
    finally:
        current_plugin_id.reset(token)


def test_persona_multi(plugin):
    from astrbot_plugin_image_generation.core.api.submission import _build_prompt
    from astrbot_plugin_image_generation.core.config.templates import (
        extract_templates_from_prompt,
    )

    manager = plugin.config_manager
    cfg = manager.export_full_config()
    row = cfg["prompt_templates"]["personas"][0]
    row.update(
        name="夜景",
        shortcut_enabled=True,
        shortcut_commands=["人物"],
        persona_image=["files/a.png", {"path": "files/b.png"}, "files/a.png", ""],
    )
    manager.save_full_config(cfg)
    manager.reload()
    target = manager.template_commands["人物"]
    result = plugin._parse_command_prompt_templates("山林", "1:1", "1K", target=target)
    assert result[3:5] == ([], ["夜景"])
    assert "红色衣服" in result[0] and "柔光" not in result[0]
    expected = ["files/a.png", "files/b.png"]
    assert [v for _, v in result[5]] == expected
    direct = _build_prompt(
        manager,
        prompt="森林",
        presets=None,
        personas=["夜景"],
        aspect_ratio="",
        resolution="",
    )
    assert [v for _, v in direct[5]] == expected
    body = extract_templates_from_prompt(
        "夜景 森林", {}, manager.personas, aspect_ratio="", resolution=""
    )
    assert [v for _, v in body[-1]] == expected
    row.update(shortcut_enabled=False, persona_image="files/old.png")
    manager.save_full_config(cfg)
    manager.reload()
    assert not manager.template_commands
    assert manager.personas["夜景"].references == ["files/old.png"]


def test_persona_files_to_provider(plugin):
    import base64

    async def run():
        files = plugin.data_dir / "files"
        files.mkdir(exist_ok=True)
        for name, color in [("one", "red"), ("two", "blue")]:
            Image.new("RGB", (40, 40), color).save(files / (name + ".png"))
        received = []

        async def handle(req):
            payload = await req.json()
            for ref in payload["refs"]:
                raw = base64.b64decode(ref.split(",", 1)[1])
                with Image.open(io.BytesIO(raw)) as img:
                    received.append(img.convert("RGB").getpixel((0, 0)))
            return web.Response(
                body=(files / "one.png").read_bytes(), content_type="image/png"
            )

        app = web.Application()
        app.router.add_post("/images", handle)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        try:
            cfg = plugin.config_manager.export_full_config()
            provider = cfg["api_providers"][0]
            provider.update(
                base_url=f"http://127.0.0.1:{runner.addresses[0][1]}",
                endpoint="/images",
                payload_json='{"prompt":"{prompt}","refs":"{reference_images}"}',
            )
            profile = provider["model_profiles"]["second"]
            profile.update(references="required", max_refs=2)
            cfg["prompt_templates"]["personas"][0].update(
                model="provider_a/second",
                persona_image=["files/two.png", "files/one.png", "files/two.png"],
            )
            plugin.config_manager.save_full_config(cfg)
            plugin.config_manager.reload()
            await plugin.initialize()
            api = main.ImageGenerationServiceImpl(plugin)
            res = await api.generate_image_files(
                prompt="森林", personas=["看板娘"], timeout_seconds=5
            )
            assert res["ok"], res
            assert len(received) == 2 and received[0][2] > 240 and received[1][0] > 240
            profile["max_refs"] = 1
            plugin.config_manager.save_full_config(cfg)
            await plugin.apply_config_update()
            failed = await api.submit_generation_task(
                prompt="森林", personas=["看板娘"]
            )
            assert not failed["ok"] and "数量" in failed["message"]
            assert len(received) == 2
        finally:
            await plugin.terminate()
            await runner.cleanup()

    asyncio.run(run())
