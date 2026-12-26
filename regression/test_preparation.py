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


def test_attempt_runtime_and_readonly_detail():
    from dataclasses import fields

    from astrbot_plugin_image_generation.core.formatting.result import (
        format_task_detail,
        format_task_list,
    )
    from astrbot_plugin_image_generation.core.shared.types import GenerationRequest
    from astrbot_plugin_image_generation.core.tasks.models import GenerationTaskItem

    assert not {f.name for f in fields(GenerationRequest)} & {
        "dispatch",
        "remote",
        "checkpoint",
        "preserving",
        "retry_status_callback",
    }
    record = GenerationTaskStore().record_from_dict(
        {"task_id": "abc", "status": "running"}
    )
    record.items[1] = GenerationTaskItem(index=1)
    frozen = record.snapshot()
    record.items[1].result_count = 3
    assert frozen.items[0].result_count == 0
    assert "abc" in format_task_detail(record)
    assert "abc" in format_task_list([record])


@pytest.mark.asyncio
async def test_expired_edit_never_falls_back_to_cached_image(plugin):
    from types import SimpleNamespace

    import astrbot.api.message_components as Comp
    from astrbot_plugin_image_generation.core.references.collector import (
        collect_tool_reference_images,
    )
    from astrbot_plugin_image_generation.core.shared.types import ImageData
    from astrbot_plugin_image_generation.core.tasks.models import (
        GenerationTaskCreationError,
    )

    broken = Comp.Image(file="base64://bad")
    event = SimpleNamespace(
        message_obj=SimpleNamespace(message=[broken]),
        unified_msg_origin="test:GroupMessage:room",
    )
    with pytest.raises(GenerationTaskCreationError, match="图片读取失败"):
        await collect_tool_reference_images(
            plugin.image_processor,
            event,
            capabilities=None,
            use_context_images=True,
            cached_context_images=[ImageData(b"old", "image/png")],
        )
