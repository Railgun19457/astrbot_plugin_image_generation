import asyncio
from unittest.mock import MagicMock

import pytest
from astrbot_plugin_image_generation.core.llm.tools import (
    ImageGenerationTool,
    ImageTaskTool,
)
from astrbot_plugin_image_generation.core.tasks.store import GenerationTaskStore


@pytest.mark.asyncio
async def test_per_artifact_claim(plugin):
    store = GenerationTaskStore()
    r = store.record_from_dict(
        dict(
            task_id="abc",
            status="succeeded",
            source="LLM工具",
            sender_id="A",
            unified_msg_origin="room",
            conversation_id="one",
            result_paths=["a.png"],
            auto_send=False,
            wakeup_meta={"agent_delivery": True},
        )
    )
    manager = plugin.task_manager
    manager._generation_tasks[r.task_id] = r
    assert not manager.claim_delivery(r, ["copy.png"])
    event = MagicMock(unified_msg_origin="room")
    event.agent_session.session_id = "one"
    tool = ImageTaskTool(plugin=plugin)

    async def call():
        return await tool.call({"event": event}, action="deliver", task="abc")

    event.get_sender_id.return_value = "B"
    assert "找不到" in await call()
    event.get_sender_id.return_value = "A"
    event.agent_session.session_id = "two"
    assert "找不到" in await call()
    event.agent_session.session_id = "one"

    async def send(*args):
        await asyncio.sleep(0)
        return True

    plugin.context.send_message.side_effect = send
    await asyncio.gather(call(), call())
    assert plugin.context.send_message.await_count == 1
    assert (
        store.record_from_dict(store.record_to_dict(r)).artifacts[0].delivery == "sent"
    )
    assert "a.png" not in await tool.call({"event": event}, action="detail", task="abc")
    assert not ImageGenerationTool(plugin=plugin).is_background_task


@pytest.mark.asyncio
async def test_uncertain_delivery_is_not_retried(plugin):
    r = GenerationTaskStore().record_from_dict(
        dict(task_id="abc", status="succeeded", result_paths=["a.png"])
    )
    plugin.task_manager._generation_tasks[r.task_id] = r
    plugin.context.send_message.side_effect = TimeoutError()
    await plugin.generation_executor.send_artifacts(r)
    await plugin.generation_executor.send_artifacts(r)
    assert plugin.context.send_message.await_count == 1
    assert r.artifacts[0].delivery == "unknown"
