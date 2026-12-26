from unittest.mock import AsyncMock

import pytest
from astrbot_plugin_image_generation.core.generation.preparation import check_admission
from astrbot_plugin_image_generation.core.tasks.models import (
    GenerationTaskCreationError,
)
from astrbot_plugin_image_generation.core.tasks.store import GenerationTaskStore


@pytest.mark.asyncio
async def test_preflight(plugin, monkeypatch):
    audit = AsyncMock(return_value=(False, "blocked"))
    monkeypatch.setattr(plugin.safety_auditor, "audit_prompt", audit)
    monkeypatch.setattr(
        plugin.usage_manager, "check_rate_limit", lambda *a, **k: "limited"
    )
    with pytest.raises(GenerationTaskCreationError, match="limited"):
        await check_admission(plugin, "room", "cat", 1)
    audit.assert_not_awaited()
    with pytest.raises(GenerationTaskCreationError, match="blocked"):
        await check_admission(plugin, "", "cat", 1)
    assert not plugin.usage_manager._reservations


def test_snapshot_and_receipt():
    store = GenerationTaskStore()
    r = store.record_from_dict(
        dict(
            task_id="abc",
            status="succeeded",
            result_paths=["a"],
            delivery_receipts=[dict(state="sent", paths=["a"])],
        )
    )
    snap = r.snapshot()
    assert r.delivery_receipts[0].state == "sent"
    r.result_paths.clear()
    assert snap.paths == ("a",)
    assert not r.snapshot().paths
