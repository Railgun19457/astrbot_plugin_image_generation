"""Regression for silent image-generation failures; no network."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from astrbot_plugin_image_generation.core.llm.result_handler import LLMResultHandler
from astrbot_plugin_image_generation.core.tasks.models import GenerationTaskStatus

class ResultRunner:
    def __init__(self, *, aborted=False):
        self.aborted = aborted
    async def step_until_done(self, _):
        if False:
            yield None
    def get_final_llm_resp(self):
        return None
    def was_aborted(self):
        return self.aborted

class FailedResultDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self, status, delivered=False, aborted=False):
        handler = SimpleNamespace(
            _send_fallback=AsyncMock(),
            task_manager=SimpleNamespace(mark_generation_task_delivered=Mock()),
        )
        record = SimpleNamespace(status=status, task_id="test")
        tool = SimpleNamespace(delivered=delivered, delivered_paths=[], delivery_failed=False)
        await LLMResultHandler._deliver_result(handler, record, ResultRunner(aborted=aborted), tool)
        return handler

    async def test_failed_task_silent_agent_falls_back(self):
        handler = await self.run_case(GenerationTaskStatus.FAILED)
        handler._send_fallback.assert_awaited_once()

    async def test_delivered_failure_is_not_repeated(self):
        handler = await self.run_case(GenerationTaskStatus.FAILED, delivered=True)
        handler._send_fallback.assert_not_awaited()

    async def test_aborted_agent_does_not_send(self):
        handler = await self.run_case(GenerationTaskStatus.FAILED, aborted=True)
        handler._send_fallback.assert_not_awaited()

    async def test_success_behavior_unchanged(self):
        handler = await self.run_case(GenerationTaskStatus.SUCCEEDED)
        handler._send_fallback.assert_not_awaited()
