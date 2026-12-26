"""PR #99 regressions for the 2.4 task terminal callback, without network."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from astrbot_plugin_image_generation.core.tasks.models import GenerationTaskStatus
from astrbot_plugin_image_generation.core.tasks.store import GenerationTaskStore


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,delivered,enabled,expected",
    [
        (GenerationTaskStatus.FAILED, False, True, 1),
        (GenerationTaskStatus.FAILED, True, True, 0),
        (GenerationTaskStatus.CANCELLED, False, True, 0),
        (GenerationTaskStatus.SUCCEEDED, False, True, 0),
        (GenerationTaskStatus.FAILED, False, False, 0),
    ],
)
async def test_failure_notification(plugin, status, delivered, enabled, expected):
    record = GenerationTaskStore().record_from_dict(
        dict(
            task_id="test",
            source="LLM工具",
            status=status.value,
            unified_msg_origin="room",
            auto_send=False,
            wakeup_meta={"agent_delivery": enabled},
            delivered=delivered,
            error="模型未返回图片",
        )
    )
    plugin.task_manager._generation_tasks[record.task_id] = record
    notify = plugin.generation_executor.notify_failure

    async def send(*args):
        await asyncio.sleep(0)
        return True

    plugin.context.send_message.side_effect = send
    await asyncio.gather(notify(record), notify(record))
    assert plugin.context.send_message.await_count == expected
    assert record.delivered == bool(delivered or expected)
    assert not record.delivered_paths


@pytest.mark.asyncio
async def test_execution_exception(plugin, monkeypatch):
    await plugin.initialize()
    try:
        monkeypatch.setattr(
            plugin.generation_executor,
            "_generate_image_requests_concurrently",
            AsyncMock(side_effect=RuntimeError("private detail")),
        )
        record = plugin.create_generation_task(
            task_id="broken",
            source="指令",
            prompt="cat",
            images_data=None,
            unified_msg_origin="qq:GroupMessage:1",
            sender_id="2",
            group_id="1",
            aspect_ratio="",
            resolution="",
            image_count=1,
            is_usage_limit_admin=False,
        )
        await plugin.task_manager.wait_generation_task_done(
            record.task_id, timeout_seconds=3
        )
        assert record.status == GenerationTaskStatus.FAILED and record.delivered
        plugin.context.send_message.assert_awaited_once()
        origin, chain = plugin.context.send_message.await_args.args
        assert origin == record.unified_msg_origin
        assert "private detail" not in chain.chain[0].text
        assert record.task_id in chain.chain[0].text
    finally:
        await plugin.terminate()
