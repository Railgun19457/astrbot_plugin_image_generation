from copy import deepcopy

import pytest
from astrbot_plugin_image_generation.core.config.changes import (
    merge_changes,
    save_changes,
)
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


@pytest.mark.parametrize("remove", [True, False])
def test_move_provider_and_rollback(plugin, remove):
    manager = plugin.config_manager
    store = plugin.session_model_store
    store.replace_all({"umo": "provider_a/second"})
    current = manager.export_full_config()
    current["prompt_templates"]["personas"][0]["model"] = "provider_a/second"
    current["model_routing"].update(
        model_order=["provider_a/first"],
        fallback_models=["provider_a/second"],
        model_fallbacks=["provider_a/first => provider_a/second"],
    )
    manager.save_full_config(current)
    patch = deepcopy(current["api_providers"])
    patch[0]["name"] = "new"

    def save():
        save_changes(
            manager, store, current, {"api_providers": patch}, {"provider_a": "new"}
        )

    if remove:
        patch[0]["available_models"] = ["second"]
        with pytest.raises(ValueError, match="全局默认"):
            save()
        assert store.all() == {"umo": "provider_a/second"}
        assert manager.export_full_config() == current
        return
    save()
    data = manager.export_full_config()
    assert store.all() == {"umo": "new/second"}
    assert data["generation"]["model"] == "new/first"
    assert data["prompt_templates"]["personas"][0]["model"] == "new/second"
    assert data["model_routing"]["model_order"] == ["new/first"]
    assert data["model_routing"]["fallback_models"] == ["new/second"]
    assert data["model_routing"]["model_fallbacks"] == ["new/first => new/second"]


def test_conflict_only_reports_fields():
    with pytest.raises(ValueError, match="model") as error:
        merge_changes(
            {"generation": {"model": "old"}},
            {"generation": {"model": "local"}},
            {"generation": {"model": "remote"}},
        )
    assert "remote" not in str(error.value)
