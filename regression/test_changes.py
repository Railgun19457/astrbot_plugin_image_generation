import pytest
from astrbot_plugin_image_generation.core.config.changes import merge_changes
from astrbot_plugin_image_generation.core.routing.preview import preview


def test_concurrent_templates():
    def cfg(a, b):
        return {
            "prompt_templates": {
                "personas": [dict(name="a", prompt=a), dict(name="b", prompt=b)]
            }
        }

    assert merge_changes(cfg(1, 1), cfg(2, 1), cfg(1, 3)) == cfg(2, 3)
    with pytest.raises(ValueError):
        merge_changes(cfg(1, 1), cfg(2, 1), cfg(3, 1))


def test_preview(plugin):
    manager = plugin.config_manager
    assert (
        preview(manager.catalog, {"prompt": "anime"}, {})[0]["model"]
        == "provider_a/second"
    )
    with pytest.raises(ValueError, match="全局默认"):
        manager.save_full_config({"api_providers": []}, sessions={})
