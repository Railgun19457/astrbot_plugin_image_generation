"""Read from a second store at each simulated process interruption."""

import json
from unittest.mock import patch

import pytest
from astrbot_plugin_image_generation.core.tasks.store import GenerationTaskStore


def setup_history(tmp_path, count=2):
    path = tmp_path / "tasks.json"
    store = GenerationTaskStore(path)
    rows = {
        str(i): store.record_from_dict(
            dict(task_id=str(i), status="succeeded", result_paths=["a.png"])
        )
        for i in range(count)
    }
    store.save(list(rows.values()))
    return path, store, rows


def test_checkpoint_compaction_and_restart(tmp_path):
    path, store, rows = setup_history(tmp_path, 1000)
    first = path.read_bytes()
    rows["0"].remote_jobs = {"1": {"id": "job123"}}
    with patch.object(store, "record_to_dict", wraps=store.record_to_dict) as convert:
        store.checkpoint(rows["0"], rows)
        assert convert.call_count == 1
    assert path.read_bytes() == first
    assert store._pending_file.stat().st_size < len(first) // 100
    restarted = GenerationTaskStore(path)
    loaded = {r.task_id: r for r in restarted.load()}
    loaded["1"].quota_settled = True
    restarted.checkpoint(loaded["1"], loaded)
    updated = GenerationTaskStore(path).load()
    assert updated[0].remote_jobs == rows["0"].remote_jobs and updated[1].quota_settled
    stale = store._pending_file.read_bytes()
    restarted.save(updated[1:])
    assert not store._pending_file.exists()
    store._pending_file.write_bytes(stale)
    assert [r.task_id for r in GenerationTaskStore(path).load()] == list(rows)[1:]


def test_interrupted_delivery(tmp_path, plugin):
    path, store, rows = setup_history(tmp_path)
    manager = plugin.task_manager
    manager._generation_store = store
    manager._generation_tasks = rows
    assert manager.claim_delivery(rows["0"], ["a.png"]) == ["a.png"]
    midway = GenerationTaskStore(path).load()[0]
    assert midway.artifacts[0].delivery == "unknown"
    manager.confirm_delivery(rows["0"], ["a.png"], sent=True)
    assert GenerationTaskStore(path).load()[0].artifacts[0].delivery == "sent"
    with patch("os.replace", side_effect=OSError("disk full")), pytest.raises(OSError):
        manager.claim_delivery(rows["1"], ["a.png"])
    assert not rows["1"].sending_paths
    assert not GenerationTaskStore(path).load()[1].sending_paths
    assert not list(tmp_path.glob("*.tmp"))


def test_snapshot_upgrade_and_bound(tmp_path):
    path, store, rows = setup_history(tmp_path, 33)
    old = json.loads(path.read_text(encoding="utf-8"))
    old.pop("snapshot_id")
    path.write_text(json.dumps(old), encoding="utf-8")
    store.load()
    store.checkpoint(rows["0"], rows)
    assert not store._pending_file.exists()
    for r in rows.values():
        r.result_count = 2
        store.checkpoint(r, rows)
    assert not store._pending_file.exists()
    assert all(r.result_count == 2 for r in GenerationTaskStore(path).load())
    store.checkpoint(rows["0"], rows)
    store._pending_file.write_bytes(b"{")
    with pytest.raises(ValueError):
        GenerationTaskStore(path).load()
    assert path.exists() and store._pending_file.exists()


def test_disabled_history_is_frozen_and_quota_only(plugin):
    manager = plugin.task_manager
    store = manager._generation_store
    row = store.record_from_dict(
        dict(task_id="old", status="succeeded", result_paths=["a.png"])
    )
    manager._generation_tasks[row.task_id] = row
    manager._save_generation_tasks()
    manager.mark_generation_task_delivered("old")
    path = plugin.data_dir / "generation_tasks.json"
    before = (path.read_bytes(), store._pending_file.read_bytes())
    manager.configure_generation_history(
        generation_history_limit=1000,
        generation_history_retention_days=0,
        enable_generation_task_history=False,
        resume_tasks_on_reload=False,
    )
    private = store.record_from_dict(
        dict(
            task_id="private",
            status="running",
            prompt="private prompt",
            reserved_count=1,
            quota_released=False,
            quota_settled=False,
            remote_jobs={"1": {"id": "remote"}},
        )
    )
    manager._generation_tasks[private.task_id] = private
    manager.record_generation_task_output("private", "secret.png")
    assert before == (path.read_bytes(), store._pending_file.read_bytes())
    restored = manager._quota_recovery_store.load()
    assert len(restored) == 1 and restored[0].result_count == 1
    assert (
        not restored[0].prompt
        and not restored[0].pending_paths
        and not restored[0].remote_jobs
    )
    manager.mark_generation_task_quota_settled("private")
    assert not manager._quota_recovery_store.load()
    assert GenerationTaskStore(path).load()[0].delivered_paths == ["a.png"]
