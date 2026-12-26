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
    plugin.context.send_message.side_effect = None
    await plugin.generation_executor.send_artifacts(r, resend=True)
    assert r.artifacts[0].delivery == "sent"
    assert plugin.context.send_message.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "agent,allowed", [(False, True), (True, True), (False, False), (True, False)]
)
async def test_tool_pipeline(plugin, monkeypatch, tmp_path, agent, allowed):
    cfg = plugin.config_manager.export_full_config()
    cfg["generation"]["agent_delivery"] = agent
    plugin.config_manager.save_full_config(cfg)
    plugin.config_manager.reload()
    await plugin.initialize()
    try:
        tools = plugin.context.add_llm_tools.call_args.args
        generate = next(t for t in tools if t.name == "generate_image")
        assert generate.is_background_task == agent
        path = str(tmp_path / "test.png")

        async def produce(*, task_id, **kwargs):
            plugin.task_manager.record_generation_task_output(task_id, path)
            return [path], 1, [], ["provider_a/first"]

        async def audit(**kwargs):
            record = plugin.task_manager.list_generation_tasks()[0]
            assert not record.result_paths and not record.artifacts
            assert not plugin.task_manager.claim_delivery(record, [path])
            return allowed, "blocked"

        monkeypatch.setattr(
            plugin.generation_executor, "_generate_image_requests_concurrently", produce
        )
        monkeypatch.setattr(plugin.safety_auditor, "audit_generated_images", audit)
        event = MagicMock(unified_msg_origin="qq:GroupMessage:room")
        event.get_sender_id.return_value = "member"
        event.get_group_id.return_value = "room"
        event.is_admin.return_value = False
        event.agent_session.session_id = "cid"
        reply = await asyncio.wait_for(generate.call({"event": event}, prompt="cat"), 3)
        assert not reply.startswith("❌"), reply
        r = plugin.task_manager.list_generation_tasks()[0]
        await plugin.task_manager.wait_generation_task_done(
            r.task_id, timeout_seconds=3
        )
        assert r.task_id in reply and path not in reply
        assert r.result_paths == ([path] if allowed else [])
        assert not r.pending_paths
        if agent and not allowed:
            assert "已发送失败通知" in reply
        if agent and allowed:
            plugin.context.send_message.assert_not_awaited()
            tool = next(t for t in tools if t.name == "manage_image_tasks")
            for _ in range(2):
                await tool.call({"event": event}, action="deliver", task=r.task_id)
        assert plugin.context.send_message.await_count == 1
        assert r.delivered_paths == r.result_paths
    finally:
        await plugin.terminate()
