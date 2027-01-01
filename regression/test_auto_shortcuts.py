"""Exercise automatic commands against the real page settings store."""

from unittest.mock import MagicMock

import pytest
from astrbot_plugin_image_generation.core import model_command
from astrbot_plugin_image_generation.core.commands.parser import parse_command
from astrbot_plugin_image_generation.core.config.changes import save_changes
from astrbot_plugin_image_generation.core.config.manager import ConfigManager


@pytest.fixture
def manager(tmp_path):
    return ConfigManager({}, settings_file=tmp_path / "settings.json")


def test_library_reload_and_command_updates(manager, tmp_path):
    manager.save_preset_template(name="晴天", prompt="阳光")
    assert not manager.shortcuts
    manager.save_full_config({"auto_shortcuts": {"presets": True}})
    assert manager.shortcuts["晴天"][1].presets == ("晴天",)
    cfg = manager.export_full_config()
    row = cfg["prompt_templates"]["preset_templates"][0]
    row["auto_shortcut"] = {"aliases": ["Sun", "晴"]}
    manager.save_full_config(cfg)
    manager.save_preset_template(name="晴天", prompt="蓝天")
    manager.save_preset_template(name="雪", prompt="雪地")
    loaded = ConfigManager({}, settings_file=tmp_path / "settings.json")
    assert set(loaded.shortcuts) == {"sun", "晴", "雪"}
    assert not loaded.export_full_config()["shortcuts"]
    loaded.delete_preset("晴天")
    assert set(loaded.shortcuts) == {"雪"}


def test_collision_and_manual_priority(manager, monkeypatch):
    monkeypatch.setattr(model_command, "command_owners", lambda: {"帮助": "测试插件"})
    cfg = manager.export_full_config()
    cfg["auto_shortcuts"].update(presets=True, personas=True)
    cfg["shortcuts"] = [{"aliases": ["画"], "target": "生图任务"}]
    cfg["prompt_templates"]["preset_templates"] = [
        {"name": n, "prompt": "test"} for n in ["画", "雪", "帮助", "生图", "bad name"]
    ]
    cfg["prompt_templates"]["personas"] = [{"name": "雪", "prompt": "test"}]
    manager.save_full_config(cfg)
    assert set(manager.shortcuts) == {"画"}
    assert manager.shortcuts["画"][0] == "生图任务"
    assert len(manager.shortcut_warnings) == 5
    cfg["prompt_templates"]["personas"][0]["name"] = "看板娘"
    manager.save_full_config(cfg)
    assert manager.shortcuts["雪"][1].presets == ("雪",)
    assert manager.shortcuts["看板娘"][1].personas == ("看板娘",)
    cfg["prompt_templates"]["personas"][0]["auto_shortcut"] = {"excluded": True}
    manager.save_full_config(cfg)
    assert "看板娘" not in manager.shortcuts
    manager.save_full_config({"auto_shortcuts": {}})
    assert set(manager.shortcuts) == {"画"}


def test_model_and_runtime_filter(manager, monkeypatch):
    cfg = manager.export_full_config()
    cfg["providers"] = [
        {
            "type": "custom_http",
            "id": name,
            "name": name,
            "enabled": True,
            "config": {"base_url": "https://example.com"},
            "defaults": {},
            "models": [
                {"id": model, "capabilities": {"text_to_image": True}, "parameters": {}}
                for model in ["anime"]
            ],
        }
        for name in ["one", "two"]
    ]
    cfg["models"] = {"anime": {"display_name": "动漫", "aliases": ["绘画", "Draw"]}}
    cfg["auto_shortcuts"]["models"] = True
    manager.save_full_config(cfg)
    assert set(manager.shortcuts) == {"动漫", "绘画", "draw"}
    cfg["models"]["anime"]["auto_shortcut"] = {"aliases": ["画画", "draw"]}
    manager.save_full_config(cfg)
    assert set(manager.shortcuts) == {"绘画", "画画", "draw"}
    row = manager.refresh_shortcut_overview()[0]
    assert row["active"] == ["画画", "draw", "绘画"]
    assert not row["skipped"]
    cmd = model_command.ImageCommandFilter("生图")
    cmd.manager = manager
    cmd.target = "生图"
    event = MagicMock(is_at_or_wake_command=True)
    event.get_message_str.return_value = "绘画 春天"
    extra = {}
    event.set_extra.side_effect = extra.__setitem__
    assert cmd.filter(event, {})
    parsed = parse_command(
        "绘画 春天", manager.command_index, extra["image_generation_shortcut"]
    )
    assert parsed.model == "anime" and parsed.prompt == "春天"
    monkeypatch.setattr(model_command, "occupied_commands", lambda: {"绘画"})
    assert not cmd.filter(event, {})
    cfg["models"]["anime"]["aliases"] = ["插图"]
    manager.save_full_config(cfg)
    assert set(manager.shortcuts) == {"插图", "画画", "draw"}
    cfg["auto_shortcuts"]["models"] = False
    manager.save_full_config(cfg)
    assert not manager.shortcuts


def test_partial_page_save_and_rollback(manager, tmp_path):
    manager.save_preset_template(name="夜景", prompt="城市灯光")
    store = MagicMock()
    store.all.return_value = {}
    base = manager.export_full_config()
    flags = {"presets": True, "personas": False, "models": False}
    save_changes(manager, store, base, {"auto_shortcuts": flags})
    before = manager.export_full_config()
    assert manager.shortcuts["夜景"][1].presets == ("夜景",)
    with pytest.raises(RuntimeError, match="reload"):
        save_changes(
            manager,
            store,
            before,
            {"auto_shortcuts": {}},
            apply=MagicMock(side_effect=[RuntimeError("reload"), None]),
        )
    assert manager.export_full_config() == before
    assert "夜景" in manager.shortcuts
    restored = ConfigManager({}, settings_file=tmp_path / "settings.json")
    assert restored.shortcuts == manager.shortcuts


def test_custom_aliases_survive_toggle_and_rename(manager):
    row = {
        "name": "绿",
        "prompt": "green",
        "auto_shortcut": {"aliases": ["leaf", "青"]},
    }
    cfg = manager.export_full_config()
    cfg["prompt_templates"]["personas"] = [row]
    cfg["auto_shortcuts"]["personas"] = True
    manager.save_full_config(cfg)
    manager.save_full_config({"auto_shortcuts": {"personas": False}})
    assert not manager.shortcuts
    row["name"] = "森林"
    manager.save_full_config(cfg)
    assert set(manager.shortcuts) == {"leaf", "青"}
    assert manager.shortcuts["leaf"][1].personas == ("森林",)
    manager.save_full_config({"shortcuts": [{"target": "预设", "aliases": ["青"]}]})
    assert manager.shortcuts["青"][0] == "预设"
    assert "leaf" in manager.shortcuts


def test_manual_model_handoff(manager):
    cfg = manager.export_full_config()
    cfg["providers"] = [
        {
            "type": "custom_http",
            "id": "demo",
            "name": "demo",
            "enabled": True,
            "config": {"base_url": "https://example.com"},
            "defaults": {},
            "models": [
                {"id": model, "capabilities": {"text_to_image": True}, "parameters": {}}
                for model in ["anime", "photo"]
            ],
        }
    ]
    cfg["auto_shortcuts"]["models"] = True
    manual = {
        "aliases": ["Anime"],
        "target": "生图",
        "parameters": {"model": "anime", "prompt": "soft", "count": 2},
    }
    cfg["shortcuts"] = [manual]
    manager.save_full_config(cfg)
    rows = {row["name"]: row for row in manager.refresh_shortcut_overview()}
    assert not manager.shortcut_warnings
    assert rows["anime"]["manual"] == ["anime"]
    assert rows["photo"]["active"] == ["photo"]
    assert manager.shortcuts["anime"][1].prompt == "soft"
    assert manager.shortcuts["anime"][1].count == 2
    manual["parameters"]["model"] = "photo"
    manager.save_full_config(cfg)
    assert "模型「photo」" in manager.shortcut_warnings[0]
    assert manager.shortcuts["anime"][1].model == "photo"
    manual["enabled"] = False
    manager.save_full_config(cfg)
    assert manager.shortcuts["anime"][1].model == "anime"
    assert not manager.shortcut_warnings


def test_owner_and_overview_updates(manager, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setitem(
        model_command.star_map, "other.plugin", SimpleNamespace(display_name="绘图助手")
    )
    monkeypatch.setattr(
        model_command, "_host_commands", lambda: iter([("夜景", "other.plugin")])
    )
    manager.save_preset_template(name="夜景", prompt="night")
    manager.save_full_config({"auto_shortcuts": {"presets": True}})
    assert "绘图助手" in manager.shortcut_warnings[0]
    assert manager.refresh_shortcut_overview()[0]["skipped"] == ["夜景"]
    monkeypatch.setattr(model_command, "_host_commands", lambda: iter([]))
    assert manager.refresh_shortcut_overview()[0]["active"] == ["夜景"]
    assert "夜景" in manager.shortcuts
    cfg = manager.export_full_config()
    row = cfg["prompt_templates"]["preset_templates"][0]
    row["auto_shortcut"] = {"excluded": True}
    manager.save_full_config(cfg)
    assert manager.refresh_shortcut_overview()[0]["excluded"]
    assert not manager.shortcuts


@pytest.mark.parametrize("kind", ["presets", "personas"])
def test_matching_templates(manager, kind):
    key = "preset_templates" if kind == "presets" else kind
    cfg = manager.export_full_config()
    cfg["prompt_templates"][key] = [{"name": "蓝", "prompt": "blue"}]
    cfg["auto_shortcuts"][kind] = True
    cfg["shortcuts"] = [
        {"aliases": ["蓝"], "target": "生图", "parameters": {kind: ["蓝"], "count": 2}}
    ]
    manager.save_full_config(cfg)
    assert not manager.shortcut_warnings
    assert manager.refresh_shortcut_overview()[0]["manual"] == ["蓝"]
    assert manager.shortcuts["蓝"][1].count == 2
