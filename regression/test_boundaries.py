import asyncio
from types import SimpleNamespace

import pytest
from astrbot_plugin_image_generation.adapter.custom_http_adapter import (
    CustomHTTPAdapter,
)
from astrbot_plugin_image_generation.core.adapters.http_transport import (
    ProtocolError,
    download,
    endpoint_url,
)
from astrbot_plugin_image_generation.core.adapters.scheduling import Group, merge_limits
from astrbot_plugin_image_generation.core.config.http_settings import validate_http
from astrbot_plugin_image_generation.core.config.profiles import (
    extension_defaults,
    incompatible,
    profiles,
)
from astrbot_plugin_image_generation.core.shared.types import (
    AdapterConfig,
    GenerationRequest,
)


@pytest.mark.parametrize(
    "patch",
    [
        {"request_mode": "bad"},
        {"submit_json": "invalid"},
        {"poll_json": {}},
        {
            "poll_json": {
                "endpoint": "https://other.example.com",
                "status_path": "state",
            }
        },
        {
            "poll_json": {
                "endpoint": "/check",
                "status_path": "state",
                "running_states": ["success"],
            }
        },
        {"cancel_json": {"enabled": True}},
        {"result_json": {"endpoint": "file:///bad", "codes": [302]}},
        {"cancel_json": {"confirm_on_http": "false"}},
    ],
)
def test_stage_checks(patch):
    cfg = {
        "__template_key": "custom_http",
        "base_url": "https://api.example.com",
        "endpoint": "/jobs",
        "request_mode": "async",
        "submit_json": {"task_id_path": "id"},
        "poll_json": {"endpoint": "/jobs/{task_id}", "status_path": "state"},
    }
    validate_http(cfg)
    with pytest.raises(ValueError):
        validate_http({**cfg, **patch})


def test_merge_group():
    first = {"schedule_group": "shared", "max_requests": 1, "min_interval_ms": 2}
    second = {"schedule_group": "shared", "max_requests": 2, "min_interval_ms": 4}
    other = {"schedule_group": "other"}
    merge_limits([SimpleNamespace(extra=x) for x in (first, second, other)])
    assert (
        first == second
        and second["max_requests"] == 1
        and second["min_interval_ms"] == 4
    )
    assert "max_requests" not in other


def test_limits():
    async def work():
        g1, g2 = Group(), Group()
        sem = asyncio.Semaphore(2)
        peak = 0
        active = 0

        async def call(g):
            nonlocal peak, active
            async with g.slot({"max_requests": 1}, sem, submit=True):
                assert g.requests == 1
                active += 1
                peak = max(peak, active)
                await asyncio.sleep(0.01)
                active -= 1

        await asyncio.gather(call(g1), call(g1), call(g2), call(g2))
        assert peak == 2
        async with g1.inflight(1):
            waiter = asyncio.create_task(g1.inflight(1).__aenter__())
            await asyncio.sleep(0)
            assert not waiter.done()
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
        assert g1.remote == 0

    asyncio.run(work())


def test_parameters():
    spec = {
        "parameters": {
            "seed": {"type": "int", "min": 1, "max": 4, "default": 2},
            "extra_test": {"type": "bool", "default": False},
        }
    }
    adapter = CustomHTTPAdapter(
        AdapterConfig(model="a", extra={"model_profiles": {"a": spec}})
    )
    context = adapter._build_placeholder_context(GenerationRequest("cat"))
    assert adapter._render_template_value(
        {
            "n": "{seed}",
            "flag": "{extra_test}",
            "optional": "{reference_images_base64_nullable}",
        },
        context,
    ) == {"n": 2, "flag": False}
    with pytest.raises(ProtocolError):
        adapter._render_template_value("{unknown}", context)
    spec["parameters"]["seed"]["default"] = 10
    with pytest.raises(ValueError):
        extension_defaults(spec)


def test_availability_and_dimensions():
    cfg = AdapterConfig(
        name="provider_a",
        available_models=["model"],
        capability_options={"text_to_image": True, "aspect_ratio": True},
        extra={
            "model_profiles": {"model": {"aliases": ["test"], "sizes": ["1024×576"]}},
            "track_availability": True,
            "discovered_ids": ["model"],
        },
    )
    assert not profiles([cfg])["provider_a/model"]["enabled"]
    cfg.extra["model_cache"] = [{"id": "model", "description": "ignore"}]
    p = profiles([cfg])["provider_a/model"]
    assert p["enabled"] and p["aliases"] == ["test"] and not p["description"]
    assert incompatible(p, 0, False, "1:1", None)
    assert not incompatible(p, 0, False, "16:9", None)
    assert incompatible(p, 1, False, None, None, edit=True)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/test",
        "http://[::1]/img",
        "file:///image",
        "https://account@api.example.com/img",
    ],
)
def test_reject_download(url):
    with pytest.raises(ProtocolError):
        asyncio.run(
            download(url, endpoint_url("https://api.example.com", "", {}), {}, None)
        )
