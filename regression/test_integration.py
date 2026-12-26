"""Exercise the real queue, plugin service, configuration store and command path offline."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from astrbot_plugin_image_generation import main
from astrbot_plugin_image_generation.adapter.openai_adapter import OpenAIAdapter
from astrbot_plugin_image_generation.core.shared.types import (
    AdapterConfig,
    GenerationRequest,
)


def test_command(plugin, monkeypatch):
    calls = []
    monkeypatch.setattr(plugin, "create_generation_task", lambda **kw: calls.append(kw))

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
        await invoke("生图 -- 夜景 2026")
        assert calls[-1]["prompt"] == "夜景 2026"
        await invoke("生图 --preset 夜景 --persona 看板娘 --count 2 -- 森林")
        assert calls[-1]["image_count"] == 2 and all(
            word in calls[-1]["prompt"] for word in ("柔光", "红色衣服", "森林")
        )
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
        assert len(calls) == 13
        plugin.config_manager.save_preset_template(name="夜景", prompt="新柔光")
        plugin.config_manager.reload()
        await invoke("夜画")
        assert calls[-1]["prompt"] == "新柔光"
        plugin.config_manager.delete_preset("夜景")
        assert "夜画" not in plugin.config_manager.template_commands
        await plugin.terminate()

    asyncio.run(check())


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


@pytest.mark.parametrize(
    "strict, editable", [(True, False), (True, True), (False, False)]
)
@pytest.mark.parametrize("reason", ["cross_channel", "fallback"])
def test_candidate_edit_and_native_size(plugin, monkeypatch, strict, editable, reason):
    from astrbot_plugin_image_generation.core.shared.types import GenerationResult
    from astrbot_plugin_image_generation.core.tasks.models import GenerationTaskRecord

    manager = plugin.config_manager
    executor = plugin.generation_executor
    primary, key = plugin.prepare_generation_model(requested_model="provider_a/first")
    candidate = "provider_a/second"
    profile = manager.catalog[candidate]
    profile.update(
        edit=editable,
        references="optional",
        native=True,
        sizes=["1216x832"],
        default_size="1216x832",
        size_policy="fixed",
    )
    store = plugin.task_manager._generation_store
    record = GenerationTaskRecord(
        "task", "指令", "room", "cat", 1, 1, "", "", model=key, strict_edit=strict
    )
    restored = store.record_from_dict(store.record_to_dict(record))
    assert restored.strict_edit is strict
    monkeypatch.setattr(plugin.task_manager, "get_generation_task", lambda _: restored)
    monkeypatch.setattr(
        plugin.task_manager, "update_generation_task_progress", MagicMock()
    )
    monkeypatch.setattr(
        manager,
        "resolve_failover_candidates",
        lambda _: [(candidate, reason, MagicMock())],
    )
    backup = MagicMock()
    backup.adapter.get_capabilities.return_value = main.ImageCapability.IMAGE_TO_IMAGE
    monkeypatch.setattr(executor.generator_pool, "get_or_create", lambda _: backup)
    run = AsyncMock(
        side_effect=[GenerationResult(error="429"), GenerationResult(images=[b"ok"])]
    )
    monkeypatch.setattr(executor, "_run_generator_request", run)
    request = GenerationRequest(
        "cat", task_id="task", images=[b"ref"], native_size="1024x1024"
    )
    result, used = asyncio.run(
        executor._generate_one_image_request(request, generator=primary)
    )
    if strict and not editable:
        assert run.await_count == 1 and result.error and used == key
    else:
        assert used == candidate and result.images
        assert run.await_args.args[1].native_size == "1216x832"


def test_preset_command_rejects_without_mutation(plugin, monkeypatch):
    manager = plugin.config_manager
    cfg = manager.export_full_config()
    cfg["prompt_templates"]["shortcuts_enabled"] = True
    manager.save_full_config(cfg)
    manager.reload()
    before = manager.export_full_config()
    aliases = manager.template_commands.copy()

    async def add(name):
        event = MagicMock(
            message_str=f"预设 添加 {name}:测试", unified_msg_origin="room"
        )
        event.plain_result.side_effect = str
        return [reply async for reply in plugin.preset_command(event)]

    assert "预设保存失败" in asyncio.run(add("生图"))[0]
    assert manager.export_full_config() == before and "生图" not in manager.presets
    assert manager.template_commands == aliases
    with monkeypatch.context() as patch:
        patch.setattr(
            manager,
            "_persist_prompt_templates_config",
            MagicMock(side_effect=OSError()),
        )
        assert "预设保存失败" in asyncio.run(add("晴天"))[0]
        assert manager.export_full_config() == before and "晴天" not in manager.presets
        assert manager.template_commands == aliases
    assert "预设已添加" in asyncio.run(add("晴天"))[0]
    manager.reload()
    assert manager.template_commands["晴天"] == ("preset", "晴天")
