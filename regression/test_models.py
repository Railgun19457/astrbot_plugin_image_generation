from types import SimpleNamespace

import pytest
from astrbot_plugin_image_generation.core.config.manager import ConfigManager
from astrbot_plugin_image_generation.core.config.profiles import (
    rank_models,
    resolve_choice,
)
from astrbot_plugin_image_generation.core.model_command import split_choice
from astrbot_plugin_image_generation.main import ImageGenerationPlugin


class Settings(dict):
    def save_config(self):
        pass


def config():
    return ConfigManager(
        Settings(
            {
                "api_providers": [
                    {
                        "name": "provider_a",
                        "__template_key": "custom_http",
                        "available_models": ["a", "b"],
                        "api_keys": ["not-a-key"],
                        "capability_options": ["文生图", "图生图"],
                        "model_profiles": {
                            "a": {
                                "aliases": ["动漫", "Anime"],
                                "shortcut_commands": ["动漫生图"],
                                "auto_select": True,
                                "priority": 9,
                                "references": "none",
                            },
                            "b": {
                                "auto_select": True,
                                "references": "required",
                                "max_refs": 2,
                                "gif": True,
                            },
                        },
                    }
                ]
            }
        )
    )


@pytest.mark.parametrize(
    "text,expected",
    [
        ("生图 动漫 猫", ("", "动漫 猫")),
        ("生图:动漫 猫 2", ("动漫", "猫 2")),
        ("生图：provider_a/a 人设 16:9 2K", ("provider_a/a", "人设 16:9 2K")),
        ("生图 --model anime gif 猫", ("anime", "gif 猫")),
    ],
)
def test_choices(text, expected):
    assert split_choice(text) == expected


@pytest.mark.parametrize("text", ["生图: 猫", "生图 --model", "生图:a --model b 猫"])
def test_ambiguous(text):
    with pytest.raises(ValueError):
        split_choice(text)


def test_host_filter(monkeypatch):
    f = ImageGenerationPlugin.generate_image_command.image_filter
    monkeypatch.setattr(f, "manager", config())
    extras = {}
    for text, ok in [
        ("生图：动漫 猫", True),
        ("生图任务", False),
        ("来生图", False),
        ("生图 猫", True),
        ("动漫生图 猫", True),
    ]:
        event = SimpleNamespace(
            get_message_str=lambda text=text: text,
            is_at_or_wake_command=True,
            set_extra=extras.__setitem__,
        )
        assert f.filter(event, {}) is ok
        event.is_at_or_wake_command = False
        assert not f.filter(event, {})
    assert extras["image_generation_shortcut"] == "provider_a/a"


def test_metadata():
    m = config()
    assert resolve_choice(m.catalog, "ANIME") == "provider_a/a"
    assert resolve_choice(m.catalog, "动漫") == "provider_a/a"
    assert "not-a-key" not in str(m.catalog)
    assert not m.resolve_adapter_config("provider_a/a").capability_options[
        "image_to_image"
    ]
    assert rank_models(m.catalog, "动漫", "", 1, True, None, None) == ["provider_a/b"]
    assert not rank_models(m.catalog, "动漫", "", 3, False, None, None)
    assert not m.auto_route


@pytest.mark.parametrize("alias", ["动漫", "auto", "ANIME", "自动", "a/b"])
def test_conflicts(alias):
    m = config()
    raw = m.export_full_config()
    raw["api_providers"][0]["model_profiles"]["b"]["aliases"] = [alias]
    with pytest.raises(ValueError):
        m.save_full_config(raw)
