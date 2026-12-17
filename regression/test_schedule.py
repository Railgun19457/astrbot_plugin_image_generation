import asyncio
import time

import pytest
from astrbot_plugin_image_generation.core.adapters.scheduling import Group, retry_after
from astrbot_plugin_image_generation.core.config.manager import ConfigManager


def test_group():
    async def check():
        g = Group()
        limiter = asyncio.Semaphore(1)
        starts = []

        async def work():
            async with g.slot(
                {"min_interval_ms": 35, "max_requests": 1}, limiter, submit=True
            ):
                starts.append(time.monotonic())

        await work()
        waiting = asyncio.create_task(work())
        await asyncio.sleep(0)
        assert not limiter.locked()
        await waiting
        assert starts[1] - starts[0] >= 0.03
        async with g.inflight(1) as lease:
            lease.pending = True
        with pytest.raises(ValueError):
            async with g.inflight(1):
                pytest.fail("released unresolved job")
        async with g.slot({"max_requests": 1}):
            blocked = asyncio.create_task(work())
            await asyncio.sleep(0)
            blocked.cancel()
            await asyncio.gather(blocked, return_exceptions=True)
        assert not g.requests

    asyncio.run(check())


@pytest.mark.parametrize(
    ("mode", "attempts"),
    [("legacy", 4), ("disabled", 1), ("inherit", 4), ("custom", 3)],
)
def test_policy(mode, attempts):
    m = ConfigManager.__new__(ConfigManager)
    cfg = m._parse_provider_config(
        {
            "__template_key": "custom_http",
            "retry_policy": mode,
            "max_retry_attempts": 0,
            "retry_count": 2,
        },
        {"max_retry_attempts": 4},
    )
    assert cfg.max_retry_attempts == attempts
    assert retry_after("15") == 15
