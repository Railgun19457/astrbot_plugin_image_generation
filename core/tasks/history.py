from __future__ import annotations

import os
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from astrbot.api import logger

from ..migrations import has_reservation_owner
from ..shared.logging import (
    log_prefix,
)
from .models import (
    ACTIVE_GENERATION_STATUSES,
    TERMINAL_GENERATION_STATUSES,
    GenerationTask,
    GenerationTaskItemStatus,
    GenerationTaskStatus,
)

LOG = log_prefix("TaskManager")


class TaskHistoryMixin:
    def load_generation_history(
        self,
        usage_manager: Any | None = None,
        *,
        resume_tasks_on_reload: bool = False,
        resume_max_age_minutes: int = 60,
    ) -> list[GenerationTask]:
        """Load persisted generation task history from disk.

        Args:
            usage_manager: Optional quota manager. When provided, unsettled
                reservations are restored before interrupted tasks are closed or
                resumed.
            resume_tasks_on_reload: Whether queued/running tasks should remain
                active and be returned for re-execution after reload.
            resume_max_age_minutes: Maximum age in minutes for resumable tasks;
                ``0`` disables expiry checks.

        Returns:
            Ordered list of active task records eligible for resuming.
        """
        self._resume_tasks_on_reload = bool(resume_tasks_on_reload)
        restored_tasks: dict[str, GenerationTask] = {}
        resumable_records: list[GenerationTask] = []
        now = datetime.now()
        loaded = {r.task_id: r for r in self._generation_store.load()}
        recovery_records = self._quota_recovery_store.load()
        history_changed = bool(recovery_records)
        for recovery in recovery_records:
            if existing := loaded.get(recovery.task_id):
                # History is frozen while disabled. Use the journal's progress
                # for billing, while keeping any previously saved user metadata.
                if self._needs_quota_recovery(existing):
                    existing.result_count = max(
                        existing.result_count, recovery.result_count
                    )
                if (
                    resume_tasks_on_reload
                    and recovery.status
                    in {GenerationTaskStatus.QUEUED, GenerationTaskStatus.RUNNING}
                    and recovery.prompt
                ):
                    loaded[recovery.task_id] = recovery
            else:
                loaded[recovery.task_id] = recovery
        loaded_records = list(loaded.values())
        if not self._enable_generation_task_history:
            loaded_records = [
                r
                for r in loaded_records
                if self._needs_quota_recovery(r)
                or (
                    resume_tasks_on_reload
                    and r.status
                    in {GenerationTaskStatus.QUEUED, GenerationTaskStatus.RUNNING}
                )
            ]
        if usage_manager is not None:
            history_changed |= usage_manager.restore_reservations(loaded_records)
        max_age = max(0, int(resume_max_age_minutes))
        for record in loaded_records:
            if record.status in ACTIVE_GENERATION_STATUSES:
                age_minutes = max(0.0, (now - record.created_at).total_seconds() / 60.0)
                expired = max_age > 0 and age_minutes > max_age
                can_resume = (
                    resume_tasks_on_reload
                    and record.status
                    in {GenerationTaskStatus.QUEUED, GenerationTaskStatus.RUNNING}
                    and not expired
                    and bool(record.prompt)
                )
                if can_resume:
                    existing_paths = [
                        path
                        for path in record.pending_paths
                        if path.strip()
                        and (
                            "://" in path
                            or path.startswith("data:")
                            or os.path.isfile(path)
                        )
                    ]
                    record.pending_paths = existing_paths
                    record.result_count = min(record.result_count, len(existing_paths))
                    for item in record.items.values():
                        if item.status == GenerationTaskItemStatus.RUNNING:
                            item.status = GenerationTaskItemStatus.PENDING
                    record.status = GenerationTaskStatus.QUEUED
                    record.message = "等待插件重载后恢复"
                    resumable_records.append(record)
                    history_changed = True
                else:
                    cancel_reason = (
                        f"插件重载时任务已超过 {max_age} 分钟有效期，已自动取消"
                        if resume_tasks_on_reload and expired
                        else "插件重启导致任务中断"
                    )
                    self._cancel_interrupted_record(record, now, reason=cancel_reason)
                    if (
                        usage_manager is not None
                        and record.usage_scope
                        and not record.quota_state_unknown
                        and not record.quota_settled
                        and not record.quota_released
                    ):
                        # restore_reservations() reserved quota for this active task.
                        # The task will not resume, so settle the images it produced
                        # and release the unused reservation.
                        settled = usage_manager.settle_task(
                            record,
                            actual_count=record.result_count
                            or len(record.result_paths),
                        )
                        record.quota_settled = record.quota_released = settled
                    history_changed = True
            restored_tasks[record.task_id] = record

        self._generation_tasks = restored_tasks
        self._generation_terminal_callbacks.clear()
        self._generation_done_callbacks.clear()
        self._generation_done_events.clear()
        self._generation_terminal_notifying.clear()
        self._generation_terminal_notified = {
            task_id
            for task_id, record in restored_tasks.items()
            if record.status in TERMINAL_GENERATION_STATUSES
        }
        self._generation_notification_tasks.clear()
        history_changed = self._trim_generation_history() or history_changed
        if history_changed:
            self._save_generation_tasks_after_completion()
        logger.info(
            f"{LOG} 已加载生图任务历史: {len(self._generation_tasks)} 条"
            + (
                f"（待重载恢复 {len(resumable_records)} 条）"
                if resumable_records
                else ""
            )
        )
        return sorted(resumable_records, key=lambda item: item.created_at)

    def _cancel_interrupted_record(
        self,
        record: GenerationTask,
        now: datetime,
        *,
        reason: str = "插件重启导致任务中断",
    ) -> None:
        record.status = GenerationTaskStatus.CANCELLED
        record.pending_paths.clear()
        record.message = record.error = reason
        record.finished_at = record.finished_at or now
        self._mark_unfinished_generation_items(
            record, status=GenerationTaskItemStatus.CANCELLED, error=record.error
        )

    def configure_generation_history(
        self,
        *,
        generation_history_limit: int,
        generation_history_retention_days: int,
        enable_generation_task_history: bool,
        resume_tasks_on_reload: bool | None = None,
    ) -> None:
        """Update generation task history persistence and retention settings.

        Args:
            generation_history_limit: Maximum retained generation task records.
            generation_history_retention_days: Maximum age for finished records;
                ``0`` disables age-based trimming.
            enable_generation_task_history: Whether task history is persisted.
            resume_tasks_on_reload: Optional toggle for persisting full active
                tasks when history is disabled.
        """
        self._generation_history_limit = max(1, generation_history_limit)
        self._generation_history_retention_days = max(
            0,
            generation_history_retention_days,
        )
        if resume_tasks_on_reload is not None:
            self._resume_tasks_on_reload = bool(resume_tasks_on_reload)
        if enable_generation_task_history and not self._enable_generation_task_history:
            # A plugin started with history disabled only loaded quota records.
            now = datetime.now()
            for record in self._generation_store.load():
                if record.task_id not in self._generation_tasks:
                    if record.is_active:
                        self._cancel_interrupted_record(record, now)
                        self._generation_terminal_notified.add(record.task_id)
                    self._generation_tasks[record.task_id] = record
            self._generation_tasks = dict(
                sorted(
                    self._generation_tasks.items(), key=lambda item: item[1].created_at
                )
            )
        self._enable_generation_task_history = bool(enable_generation_task_history)
        self._trim_generation_history()
        self._save_generation_tasks()

    def _save_generation_tasks(self, changed: GenerationTask | None = None) -> None:
        """Persist serializable generation task metadata to disk."""
        records = self._generation_tasks.values()
        if self._enable_generation_task_history:
            if (
                changed is not None
                and self._generation_tasks.get(changed.task_id) is changed
            ):
                self._generation_store.checkpoint(changed, self._generation_tasks)
            else:
                self._generation_store.save(list(records))
            self._quota_recovery_store.clear()
            return

        # Keep quota recovery separate from the history that was saved before
        # disabling the setting. Preserve full active metadata only when
        # reload-resume is enabled; quota-only records stay stripped.
        recovery_records: list[GenerationTask] = []
        for record in records:
            if self._resume_tasks_on_reload and record.status in {
                GenerationTaskStatus.QUEUED,
                GenerationTaskStatus.RUNNING,
            }:
                recovery_records.append(record)
                continue
            if self._needs_quota_recovery(record):
                recovery_records.append(
                    replace(
                        record,
                        conversation_id="",
                        prompt="",
                        optimized_prompt="",
                        prompt_optimization_status="",
                        negative_prompt=None,
                        parameters={},
                        primary=None,
                        user_prompt="",
                        prompt_summary="",
                        message="",
                        error="",
                        error_code="",
                        error_retryable=None,
                        billing_status="",
                        result_count=record.result_count or len(record.result_paths),
                        pending_paths=[],
                        delivery_receipts=[],
                        sending_paths=[],
                        result_paths=[],
                        delivered_paths=[],
                        reference_image_paths=[],
                        remote_jobs={},
                        wakeup_meta={},
                        items={},
                    )
                )
        if recovery_records:
            self._quota_recovery_store.save(recovery_records)
        else:
            self._quota_recovery_store.clear()

    def checkpoint_remote(self, record=None):
        self._save_generation_tasks(record)

    def _save_generation_tasks_after_completion(self, record=None) -> None:
        # The store logs write failures. Completion callbacks still need to run.
        with suppress(OSError):
            self._save_generation_tasks(record)

    @staticmethod
    def _needs_quota_recovery(record: GenerationTask) -> bool:
        return bool(
            has_reservation_owner(record)
            and not record.quota_state_unknown
            and not record.quota_settled
            and not record.quota_released
        )

    def _must_keep_quota_record(self, record: GenerationTask) -> bool:
        return record.is_active or self._needs_quota_recovery(record)

    def _trim_generation_history(self) -> bool:
        """Keep finished task history bounded while preserving active tasks."""
        changed = False
        if self._generation_history_retention_days > 0:
            cutoff = datetime.now() - timedelta(
                days=self._generation_history_retention_days
            )
            for task_id, record in list(self._generation_tasks.items()):
                if self._must_keep_quota_record(record):
                    continue
                finished_at = (
                    record.finished_at or record.started_at or record.created_at
                )
                if finished_at >= cutoff:
                    continue
                del self._generation_tasks[task_id]
                self._discard_generation_task_bookkeeping(task_id)
                changed = True

        overflow = len(self._generation_tasks) - self._generation_history_limit
        if overflow <= 0:
            return changed

        for task_id, record in list(self._generation_tasks.items()):
            if overflow <= 0:
                break
            if self._must_keep_quota_record(record):
                continue
            del self._generation_tasks[task_id]
            self._discard_generation_task_bookkeeping(task_id)
            overflow -= 1
            changed = True
        return changed
