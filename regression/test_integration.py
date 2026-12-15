"""Exercise the real queue, plugin service, configuration store and command path offline."""

import asyncio
import io
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import web
from astrbot_plugin_image_generation import main
from astrbot_plugin_image_generation.adapter.openai_adapter import OpenAIAdapter
from astrbot_plugin_image_generation.core.config.store import default_page_settings
from astrbot_plugin_image_generation.core.shared.types import (
    AdapterConfig,
    GenerationRequest,
)
from PIL import Image


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    monkeypatch.setattr(main.StarTools, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "get_astrbot_temp_path", lambda: str(tmp_path / "temp"))
    monkeypatch.setattr(main.ImageGenerationPageAPI, "register", lambda self: None)
    cfg = default_page_settings()
    cfg["api_providers"] = [
        {
            "__template_key": "custom_http",
            "name": "provider_a",
            "base_url": "https://api.example.com",
            "capability_options": ["文生图", "宽高比", "分辨率"],
            "available_models": ["first", "second"],
            "model_profiles": {
                "second": {
                    "aliases": ["动漫", "anime"],
                    "auto_select": True,
                    "shortcut_commands": ["动漫生图"],
                }
            },
        }
    ]
    cfg["generation"].update(model="provider_a/first", max_image_count=4)
    cfg["model_routing"]["auto_route"] = True
    cfg["user_limits"].update(
        rate_limit_seconds=0,
        enable_user_daily_limit=True,
        enable_group_daily_limit=True,
        user_daily_limit_count=3,
        group_daily_limit_count=4,
    )
    cfg["prompt_templates"]["preset_templates"] = [{"name": "夜景", "prompt": "柔光"}]
    cfg["prompt_templates"]["personas"] = [{"name": "看板娘", "prompt": "红色衣服"}]
    ctx = MagicMock()
    ctx.send_message = AsyncMock(return_value=True)
    return main.ImageGenerationPlugin(ctx, cfg)


def test_command(plugin, monkeypatch):
    calls = []
    monkeypatch.setattr(plugin, "create_generation_task", lambda **kw: calls.append(kw))
    monkeypatch.setattr(
        main, "collect_command_reference_images", AsyncMock(return_value=[])
    )

    async def invoke(text):
        event = MagicMock(
            message_str=text, unified_msg_origin="platform:GroupMessage:room"
        )
        event.get_message_str.return_value = text
        event.is_at_or_wake_command = True
        event.is_admin.return_value = False
        event.plain_result.side_effect = lambda s: s
        event.message_obj.message = []
        extra = {}
        event.set_extra.side_effect = extra.__setitem__
        event.get_extra.side_effect = extra.get
        event.get_sender_id.return_value = "member"
        event.get_group_id.return_value = "room"
        assert plugin.generate_image_command.image_filter.filter(event, {})
        result = [x async for x in plugin.generate_image_command(event)]
        event.stop_event.assert_called_once()
        return result

    async def check():
        await plugin.initialize()
        results = await asyncio.gather(
            invoke("生图:动漫 夜景 看板娘 森林 16:9 2K 2"),
            invoke("生图 一只猫"),
            invoke("动漫生图 插画"),
            invoke("生图：自动 森林"),
            invoke("生图 --model ANIME 头像"),
        )
        assert len(calls) == 5, results
        assert [c["model"] for c in calls].count("provider_a/second") == 4
        chosen = next(c for c in calls if c["image_count"] == 2)
        assert (
            "动漫" not in chosen["prompt"]
            and "红色衣服" in chosen["prompt"]
            and "柔光" in chosen["prompt"]
        )
        assert (chosen["aspect_ratio"], chosen["resolution"]) == ("16:9", "2K")
        assert "未知" in str(await invoke("生图:missing cat"))
        assert len(calls) == 5 and plugin.session_model_store.all() == {}
        assert plugin.resolve_session_model()[0] == "provider_a/first"
        cfg = plugin.config_manager.export_full_config()
        cfg["model_routing"]["command_aliases"] = ["画图", "Draw"]
        cfg["prompt_templates"]["preset_templates"][0]["model"] = "provider_a/second"
        cfg["prompt_templates"]["personas"][0]["model"] = "provider_a/first"
        plugin.config_manager.save_full_config(cfg)
        plugin.config_manager.reload()
        await invoke("画图 夜景 看板娘 森林 1216x832 2")
        assert (
            calls[-1]["requested_model"] == "provider_a/second"
            and calls[-1]["pixels"] == "1216x832"
        )
        assert "1216" not in calls[-1]["prompt"]
        await invoke("draw：provider_a/first 夜景 森林")
        assert calls[-1]["model"] == "provider_a/first"
        await invoke("生图 看板娘 森林")
        assert calls[-1]["requested_model"] == "provider_a/first"
        cfg["prompt_templates"]["preset_templates"][0]["model"] = "missing/model"
        plugin.config_manager.save_full_config(cfg)
        plugin.config_manager.reload()
        assert "不可用" in str(await invoke("生图 夜景 森林"))
        assert len(calls) == 8
        preset = cfg["prompt_templates"]["preset_templates"][0]
        preset.update(
            model="provider_a/second",
            shortcut_enabled=True,
            shortcut_commands=["夜画", "Night"],
        )
        persona = cfg["prompt_templates"]["personas"][0]
        persona.update(shortcut_enabled=True)
        plugin.config_manager.save_full_config(cfg)
        plugin.config_manager.reload()
        await invoke("夜画")
        assert (
            calls[-1]["prompt"] == "柔光" and calls[-1]["model"] == "provider_a/second"
        )
        await invoke("看板娘")
        assert calls[-1]["prompt"] == "红色衣服" and calls[-1]["personas"] == ["看板娘"]
        await invoke("NIGHT:provider_a/first 山林 1216x832 2")
        assert (
            calls[-1]["model"] == "provider_a/first" and calls[-1]["image_count"] == 2
        )
        assert "山林" in calls[-1]["prompt"] and calls[-1]["pixels"] == "1216x832"
        assert len(calls) == 11
        plugin.config_manager.save_preset_template(name="夜景", prompt="新柔光")
        plugin.config_manager.reload()
        await invoke("夜画")
        assert calls[-1]["prompt"] == "新柔光"
        plugin.config_manager.delete_preset("夜景")
        assert "夜画" not in plugin.config_manager.template_commands
        await plugin.terminate()

    asyncio.run(check())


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
            identity = dict(
                unified_msg_origin=scope, sender_id="member", group_id="room"
            )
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


@pytest.mark.parametrize("gif", [True, False])
def test_openai_payload(gif):
    adapter = OpenAIAdapter(
        AdapterConfig(model="example-model-v1", extra={"auto_gif": True})
    )
    body = adapter._build_payload(GenerationRequest("cat", gif_requested=gif))
    assert body["output_format"] == ("gif" if gif else "png")
    if gif:
        assert (
            type(body["frame_count"]) is int and type(body["frame_duration_ms"]) is int
        )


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


def test_manual_choice_blocks_failover(plugin, monkeypatch):
    from astrbot_plugin_image_generation.core.shared.types import GenerationResult

    generator, key = plugin.prepare_generation_model(requested_model="动漫")
    monkeypatch.setattr(
        plugin.generation_executor,
        "_run_generator_request",
        AsyncMock(return_value=GenerationResult(error="no output")),
    )
    monkeypatch.setattr(
        plugin.task_manager,
        "get_generation_task",
        lambda key: MagicMock(model_locked=True),
    )
    monkeypatch.setattr(
        plugin.config_manager,
        "resolve_failover_candidates",
        lambda key: pytest.fail("explicit choice must not fail over"),
    )
    result, model = asyncio.run(
        plugin.generation_executor._generate_one_image_request(
            GenerationRequest("cat", task_id="task"), generator=generator
        )
    )
    assert model == key and result.error


def test_all_adapter_factories(plugin):
    from astrbot_plugin_image_generation.core.shared.types import AdapterType

    for kind in AdapterType:
        adapter = main.create_adapter(
            AdapterConfig(type=kind), oauth_store=plugin.codex_oauth_store
        )
        assert isinstance(adapter.get_capabilities(), main.ImageCapability)


@pytest.mark.parametrize("cmd", ["生图", "/绘图", "动漫生图", "abc:123", "生图模型"])
def test_reserved_command(plugin, cmd):
    cfg = plugin.config_manager.export_full_config()
    cfg["model_routing"]["command_aliases"] = [cmd]
    with pytest.raises(ValueError):
        plugin.config_manager.save_full_config(cfg)


def test_size_policy(plugin):
    from astrbot_plugin_image_generation.core.config.profiles import select_size

    cfg = plugin.config_manager.export_full_config()
    row = cfg["api_providers"][0]["model_profiles"]["second"]
    row.update(
        resolutions=["1216x832"],
        sizes=["832x1216", "1024x1024"],
        default_size="1024x1024",
    )
    plugin.config_manager.save_full_config(cfg)
    plugin.config_manager.reload()
    p = plugin.config_manager.catalog["provider_a/second"]
    assert select_size(p, None, None) == "1024x1024"
    assert select_size(p, "3:2", "1K") == "1216x832"
    assert select_size(p, "2:3", "2K") == "832x1216"
    assert select_size(p, None, None, "1216x832") == "1216x832"
    with pytest.raises(ValueError):
        select_size(p, None, None, "1280x720")
    assert select_size(dict(p, size_policy="fixed"), "3:2", "2K") == "1024x1024"
    with pytest.raises(ValueError):
        select_size(dict(p, size_policy="strict"), "3:2", "2K")


@pytest.mark.parametrize("alias", ["生图", "画图", "动漫生图", "alpha", "/错误", "a:b"])
def test_template_conflict(plugin, alias):
    cfg = plugin.config_manager.export_full_config()
    cfg["model_routing"]["command_aliases"] = ["画图"]
    cfg["prompt_templates"]["preset_templates"][0].update(
        shortcut_enabled=True, shortcut_commands=["Alpha"]
    )
    cfg["prompt_templates"]["personas"][0].update(
        shortcut_enabled=True, shortcut_commands=[alias]
    )
    with pytest.raises(ValueError):
        plugin.config_manager.save_full_config(cfg)
    assert not plugin.config_manager.template_commands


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


def test_global_template_shortcuts(plugin):
    manager = plugin.config_manager
    cfg = manager.export_full_config()
    templates = cfg["prompt_templates"]
    templates["preset_templates"][0].update(shortcut_commands=["夜画"])
    templates["personas"][0].update(shortcut_enabled=True)
    for enabled in (True, False, True):
        templates["shortcuts_enabled"] = enabled
        manager.save_full_config(cfg)
        manager.reload()
        expected = {"夜画": ("preset", "夜景"), "看板娘": ("persona", "看板娘")}
        assert manager.template_commands == (expected if enabled else {})
        assert "动漫生图" in manager.shortcuts
        assert (
            manager.export_full_config()["prompt_templates"]["shortcuts_enabled"]
            is enabled
        )
    templates["personas"][0]["shortcut_commands"] = ["夜画"]
    with pytest.raises(ValueError):
        manager.save_full_config(cfg)


def test_disabled_plugin_releases_command(plugin, monkeypatch):
    from types import SimpleNamespace

    from astrbot.core.star.star_handler import StarHandlerRegistry, star_map
    from astrbot_plugin_image_generation.core import model_command

    registry = StarHandlerRegistry()
    owner = SimpleNamespace(activated=False)
    monkeypatch.setitem(star_map, "test.other", owner)
    handler = SimpleNamespace(
        event_type=model_command.EventType.AdapterMessageEvent,
        handler_module_path="test.other",
        handler_full_name="test.other_draw",
        enabled=True,
        extras_configs={},
        event_filters=[model_command.CommandFilter("画")],
    )
    registry.append(handler)
    monkeypatch.setattr(model_command, "star_handlers_registry", registry)
    manager = plugin.config_manager
    cfg = manager.export_full_config()
    cfg["model_routing"]["command_aliases"] = ["画"]
    manager.save_full_config(cfg)
    manager.reload()
    image_filter = plugin.generate_image_command.image_filter
    monkeypatch.setattr(image_filter, "manager", manager)
    event = MagicMock(is_at_or_wake_command=True)
    event.get_message_str.return_value = "画 一只猫"
    assert image_filter.filter(event, {})

    owner.activated = True
    assert not image_filter.filter(event, {})
    with pytest.raises(ValueError, match="冲突.*画"):
        manager.save_full_config(cfg)

    handler.enabled = False
    manager.save_full_config(cfg)
    assert image_filter.filter(event, {})
