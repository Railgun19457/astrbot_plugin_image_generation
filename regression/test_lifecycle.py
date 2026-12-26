import pytest
from astrbot_plugin_image_generation.core.tasks.store import GenerationTaskStore


@pytest.mark.parametrize(
    "status", ["queued", "running", "failed", "cancelled", "succeeded"]
)
def test_legacy_visibility(status):
    store = GenerationTaskStore()
    record = store.record_from_dict(
        dict(
            task_id="1234", status=status, result_paths=["private.png"], result_count=1
        )
    )
    assert record.result_paths == (["private.png"] if status == "succeeded" else [])
    assert bool(record.pending_paths) == (status in ("running", "queued"))
    restored = store.record_from_dict(store.record_to_dict(record))
    assert restored.artifacts == record.artifacts
    assert restored.pending_paths == record.pending_paths


def test_stage_failure(plugin, monkeypatch):
    def fail(*args):
        assert plugin.usage_manager._reservations
        raise OSError("disk full")

    monkeypatch.setattr(plugin, "_stage_task_reference_images", fail)
    with pytest.raises(OSError):
        plugin.create_generation_task(
            task_id="test",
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
    assert not plugin.usage_manager._reservations
