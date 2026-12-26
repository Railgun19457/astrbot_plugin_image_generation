from copy import deepcopy

import pytest
from astrbot_plugin_image_generation.core.routing.catalog import (
    matched_terms,
    rank_models,
)
from astrbot_plugin_image_generation.core.routing.policy import failover, scope_for
from astrbot_plugin_image_generation.core.tasks.store import GenerationTaskStore


def test_match_boundaries_and_ties(plugin):
    p = plugin.config_manager.catalog["provider_a/second"]
    p.update(tags=["ani", "猫", "anime"], aliases=["Anime"])
    assert matched_terms(p, "animal 画猫") == ["猫"]
    assert matched_terms(p, "ANIME风格") == ["anime"]
    catalog = {"a": p, "b": deepcopy(p)}
    assert rank_models(catalog, "", "b", 0, False, None, None, prefer_session=True) == [
        "b",
        "a",
    ]
    assert rank_models(catalog, "", "b", 0, False, None, None) == ["a", "b"]


def test_scope_and_fallback(plugin):
    m = plugin.config_manager
    assert scope_for(m, "explicit", "") == "pinned"
    cfg = m.export_full_config()
    primary = cfg["api_providers"][0]
    primary["model_profiles"]["first"] = {"auto_select": True}
    cfg["api_providers"].append(
        dict(primary, name="backup", available_models=["first"], model_profiles={})
    )
    cfg["model_routing"].update(
        same_model_sources=["explicit"],
        enable_cross_channel_retry=True,
        enable_fallback_models=True,
        fallback_models=["provider_a/second"],
    )
    m.save_full_config(cfg)
    m.reload()
    assert scope_for(m, "template", "") == "pinned"
    assert scope_for(m, "explicit", "") == "same_model"
    store = GenerationTaskStore()
    r = store.record_from_dict(
        dict(
            task_id="abc",
            route_scope="same_model",
            requested_pixels="832x1216",
            auto_candidates=["provider_a/second"],
        )
    )
    assert [key for key, *_ in failover(m, "provider_a/first", r)] == ["backup/first"]
    r.route_scope = "auto"
    restored = store.record_from_dict(store.record_to_dict(r))
    assert restored.requested_pixels == "832x1216"
    assert [key for key, *_ in failover(m, "provider_a/first", restored)] == [
        "backup/first",
        "provider_a/second",
    ]


@pytest.mark.asyncio
async def test_service_auto(plugin, monkeypatch):
    from unittest.mock import AsyncMock

    from astrbot_plugin_image_generation.core.api.service import (
        ImageGenerationServiceImpl,
    )

    await plugin.initialize()
    try:
        monkeypatch.setattr(
            plugin.generation_executor,
            "_generate_image_requests_concurrently",
            AsyncMock(return_value=([], 0, [], [])),
        )
        result = await ImageGenerationServiceImpl(plugin).submit_generation_task(
            prompt="anime", model="auto"
        )
        assert result["ok"], result
        r = plugin.task_manager.get_generation_task(result["task_id"])
        assert (
            r.model == "provider_a/second"
            and r.route_scope == "auto"
            and not r.model_locked
        )
    finally:
        await plugin.terminate()
