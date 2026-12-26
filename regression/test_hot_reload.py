import asyncio
from unittest.mock import AsyncMock

import pytest
from astrbot_plugin_image_generation.core.adapters.scheduling import RequestLimit


@pytest.mark.asyncio
async def test_limit_resizes_without_new_permits():
    gate = RequestLimit(2)
    await gate.acquire()
    await gate.acquire()
    gate.resize(1)
    waiter = asyncio.create_task(gate.acquire())
    await asyncio.sleep(0)
    gate.release()
    await asyncio.sleep(0)
    assert not waiter.done()
    gate.resize(2)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert gate.active == 1
    gate.release()
    assert not gate.waiting and not gate.active


@pytest.mark.asyncio
async def test_hot_reload(plugin, monkeypatch):
    await plugin.initialize()
    try:
        before = plugin.generator
        gate = plugin.generation_executor.request_semaphore
        await gate.acquire()
        cfg = plugin.config_manager.export_full_config()
        cfg["prompt_templates"]["personas"][0]["prompt"] = "blue"
        plugin.config_manager.save_full_config(cfg)
        await plugin.apply_config_update()
        assert before is plugin.generator
        assert plugin.config_manager.personas["看板娘"].prompt == "blue"
        cfg["generation_runtime"]["max_concurrent_tasks"] = 1
        plugin.config_manager.save_full_config(cfg)
        await plugin.apply_config_update()
        assert (
            gate is plugin.generation_executor.request_semaphore
            and gate.limit == 1
            and gate.active == 1
        )
        gate.release()
        old = plugin.generator
        close = AsyncMock()
        monkeypatch.setattr(old, "close", close)
        cfg["api_providers"][0]["base_url"] = "https://another.example.com"
        plugin.config_manager.save_full_config(cfg)
        await plugin.apply_config_update()
        assert plugin.generator is not old
        close.assert_awaited_once()
    finally:
        await plugin.terminate()
