from __future__ import annotations

import asyncio
import os
from collections.abc import Callable, Coroutine
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from astrbot.api import logger

from ..shared.constants import (
    DEFAULT_ENABLE_GENERATION_TASK_HISTORY,
    DEFAULT_GENERATION_TASK_HISTORY_LIMIT,
    DEFAULT_GENERATION_TASK_HISTORY_RETENTION_DAYS,
    TASK_ERROR_MAX_CHARS,
    TASK_ITEM_ERROR_MAX_CHARS,
)
from ..shared.logging import (
    format_log_event,
    format_optional,
    format_seconds,
    log_prefix,
    mask_sensitive,
    safe_log_error_body,
    safe_log_text,
)
from .models import (
    ACTIVE_GENERATION_ITEM_STATUSES,
    ACTIVE_GENERATION_STATUSES,
    TERMINAL_GENERATION_STATUSES,
    DeliveryReceipt,
    GenerationQueueItem,
    GenerationTaskCreationError,
    GenerationTaskItem,
    GenerationTaskItemStatus,
    GenerationTaskRecord,
    GenerationTaskStatus,
    coerce_generation_item_status,
)
from .runtime import (
    BackgroundTaskMixin,
    GenerationQueueRunnerMixin,
    GenerationTaskNotifierMixin,
)
from .store import GenerationTaskStore

LOG = log_prefix("TaskManager")


def _task_elapsed(record: GenerationTaskRecord) -> str:
    """Return a compact task timing summary for logs."""
    queued = record.queued_seconds
    duration = record.duration_seconds
    if duration is None:
        return f"排队={format_seconds(queued)}"
    return f"排队={format_seconds(queued)}，耗时={format_seconds(duration)}"


def _task_creation_summary(record: GenerationTaskRecord) -> str:
    """Return a compact creation summary for generation task logs."""
    return (
        f"来源={safe_log_text(record.source)}，"
        f"用户={mask_sensitive(record.unified_msg_origin)}，"
        f"数量={record.requested_count}张，"
        f"参考图={record.reference_image_count}张，"
        f"{record.preset_label}={format_optional(record.preset)}，"
        f"宽高比={safe_log_text(record.aspect_ratio)}，"
        f"分辨率={safe_log_text(record.resolution)}"
    )


def _task_failure_summary(record: GenerationTaskRecord) -> str:
    """Return a compact failure summary for generation task logs."""
    return (
        f"来源={safe_log_text(record.source)}，"
        f"用户={mask_sensitive(record.unified_msg_origin)}，"
        f"数量={record.requested_count}张，"
        f"结果={record.result_count}张，"
        f"{_task_elapsed(record)}，"
        f"错误={record.error}"
    )


GenerationTaskCallback = Callable[[GenerationTaskRecord], Any]
GenerationCoroutineFactory = Callable[[], Coroutine[Any, Any, Any]]


class TaskManager(
    BackgroundTaskMixin,
    GenerationQueueRunnerMixin,
    GenerationTaskNotifierMixin,
):
    """Unified task manager for background and generation tasks."""

    def __init__(
        self,
        generation_history_limit: int = DEFAULT_GENERATION_TASK_HISTORY_LIMIT,
        generation_history_retention_days: int = DEFAULT_GENERATION_TASK_HISTORY_RETENTION_DAYS,
        enable_generation_task_history: bool = DEFAULT_ENABLE_GENERATION_TASK_HISTORY,
        max_queued_generation_tasks: int = 20,
        persistence_file: str | Path | None = None,
    ):
        self.background_tasks: set[asyncio.Task] = set()
        self._generation_tasks: dict[str, GenerationTaskRecord] = {}
        self._generation_terminal_callbacks: dict[
            str, list[GenerationTaskCallback]
        ] = {}
        self._generation_done_callbacks: dict[str, list[GenerationTaskCallback]] = {}
        self._generation_done_events: dict[str, asyncio.Event] = {}
        self._generation_terminal_notifying: set[str] = set()
        self._generation_terminal_notified: set[str] = set()
        self._generation_notification_tasks: dict[str, asyncio.Task] = {}
        self._generation_history_limit = max(1, generation_history_limit)
        self._generation_history_retention_days = max(
            0,
            generation_history_retention_days,
        )
        self._enable_generation_task_history = bool(enable_generation_task_history)
        self._generation_queue: asyncio.Queue[GenerationQueueItem | None] = (
            asyncio.Queue()
        )
        self._max_queued_generation_tasks = max(1, max_queued_generation_tasks)
        self._generation_workers: set[asyncio.Task] = set()
        self._running_generation_tasks: set[asyncio.Task] = set()
        self._generation_worker_target_count = 0
        self._generation_worker_sequence = 0
        self._accepting_generation_tasks = False
        self._generation_shutdown = False
        self._resume_tasks_on_reload = False
        self._preserving_active_tasks = False
        self._generation_store = GenerationTaskStore(persistence_file)
        history_path = Path(persistence_file) if persistence_file else None
        self._quota_recovery_store = GenerationTaskStore(
            history_path.with_suffix(".quota.json") if history_path else None
        )

    def get_generation_queue_rejection(self) -> tuple[str, str] | None:
        """Return the current reason for rejecting a new generation task.

        Returns:
            ``None`` if a new generation task can be accepted, otherwise a
            stable error code and user-facing message.
        """
        if not self._accepting_generation_tasks or self._generation_shutdown:
            logger.debug(
                f"{LOG} "
                + format_log_event(
                    "任务提交拒绝",
                    原因="任务队列未开放或正在关闭",
                )
            )
            return "task_manager_closed", "生图任务队列暂不可用，请稍后再试"
        if self._queued_generation_task_count() >= self._max_queued_generation_tasks:
            logger.warning(
                f"{LOG} "
                + format_log_event(
                    "任务提交拒绝",
                    原因="队列已满",
                    排队=f"{self._queued_generation_task_count()}/{self._max_queued_generation_tasks}",
                )
            )
            return "queue_full", "生图任务队列已满，请稍后再试"
        return None

    def can_accept_generation_task(self) -> bool:
        """Return whether a new generation task can currently be accepted."""
        return self.get_generation_queue_rejection() is None

    def create_generation_task(
        self,
        coro_factory: GenerationCoroutineFactory,
        *,
        task_id: str,
        source: str,
        unified_msg_origin: str,
        prompt: str,
        reference_image_count: int,
        requested_count: int,
        aspect_ratio: str,
        resolution: str,
        conversation_id: str = "",
        model: str = "",
        native_size: str = "",
        model_locked: bool = False,
        route_scope: str = "configured",
        auto_candidates: tuple[str, ...] = (),
        requested_pixels: str = "",
        strict_edit: bool = False,
        preset: str | None = None,
        preset_label: str = "预设",
        usage_scope: str = "",
        quota_version: int = 1,
        sender_id: str = "",
        quota_caller_type: str = "legacy",
        quota_scopes: dict[str, str] | None = None,
        quota_exempt: bool = False,
        reserved_count: int = 0,
        quota_date: str = "",
        is_usage_limit_admin: bool = False,
        auto_send: bool = True,
        gif_requested: bool = False,
        reference_image_paths: list[str] | None = None,
        wakeup_meta: dict[str, Any] | None = None,
        terminal_callback: GenerationTaskCallback | None = None,
    ) -> GenerationTaskRecord:
        """Create and enqueue an image generation task."""
        if rejection := self.get_generation_queue_rejection():
            code, message = rejection
            raise GenerationTaskCreationError(code, message)
        if task_id in self._generation_tasks:
            logger.warning(
                f"{log_prefix('Task', task_id)} "
                + format_log_event("任务提交拒绝", 原因="任务 ID 冲突")
            )
            raise GenerationTaskCreationError(
                "task_id_conflict",
                f"生图任务 ID 冲突: {task_id}",
            )

        safe_requested_count = max(1, requested_count)
        full_prompt = str(prompt or "")
        record = GenerationTaskRecord(
            task_id=task_id,
            source=source,
            unified_msg_origin=unified_msg_origin,
            conversation_id=str(conversation_id or "").strip(),
            prompt_summary=safe_log_text(full_prompt, 80),
            prompt=full_prompt,
            reference_image_count=reference_image_count,
            requested_count=safe_requested_count,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            native_size=native_size,
            model_locked=model_locked,
            route_scope=route_scope,
            auto_candidates=auto_candidates,
            requested_pixels=requested_pixels,
            strict_edit=strict_edit,
            model=str(model or "").strip(),
            preset=preset,
            preset_label=preset_label,
            items={
                index: GenerationTaskItem(index=index)
                for index in range(1, safe_requested_count + 1)
            },
            usage_scope=usage_scope,
            quota_version=quota_version,
            sender_id=sender_id,
            quota_caller_type=quota_caller_type,
            quota_scopes=dict(quota_scopes or {}),
            quota_exempt=quota_exempt,
            quota_date=str(quota_date or "").strip(),
            reserved_count=max(0, reserved_count),
            is_usage_limit_admin=bool(is_usage_limit_admin),
            auto_send=bool(auto_send),
            gif_requested=bool(gif_requested),
            reference_image_paths=list(reference_image_paths or []),
            wakeup_meta=dict(wakeup_meta or {}),
        )
        self._generation_tasks[task_id] = record
        self._generation_terminal_notified.discard(task_id)
        if terminal_callback:
            self.add_generation_task_terminal_callback(task_id, terminal_callback)
        self._trim_generation_history()

        try:
            self._save_generation_tasks()
        except Exception:
            del self._generation_tasks[task_id]
            self._discard_generation_task_bookkeeping(task_id)
            raise
        try:
            self._generation_queue.put_nowait(
                GenerationQueueItem(task_id=task_id, coro_factory=coro_factory)
            )
        except Exception:
            del self._generation_tasks[task_id]
            self._discard_generation_task_bookkeeping(task_id)
            self._save_generation_tasks()
            raise
        logger.info(
            f"{log_prefix('Task', task_id)} "
            + format_log_event("任务提交", 摘要=_task_creation_summary(record))
        )
        logger.debug(
            f"{log_prefix('Task', task_id)} 生图任务提示词摘要: "
            f"提示词={safe_log_text(prompt, 80)}"
        )
        return record

    def is_preserving_active_tasks_for_reload(self) -> bool:
        """Return whether shutdown is preserving active tasks for plugin reload."""
        return bool(self._preserving_active_tasks)

    def enqueue_resumed_generation_task(
        self,
        task_id: str,
        coro_factory: GenerationCoroutineFactory,
        *,
        terminal_callback: GenerationTaskCallback | None = None,
    ) -> bool:
        """Re-enqueue a persisted task restored across a plugin reload.

        Args:
            task_id: Restored generation task ID.
            coro_factory: Coroutine factory executing the remaining work.
            terminal_callback: Optional terminal callback (e.g. quota settlement).

        Returns:
            Whether the task was enqueued successfully.
        """
        record = self._generation_tasks.get(task_id)
        if not record or record.status not in {
            GenerationTaskStatus.QUEUED,
            GenerationTaskStatus.RUNNING,
        }:
            return False
        record.status = GenerationTaskStatus.QUEUED
        record.message = "插件重载后继续执行"
        self._generation_terminal_notified.discard(task_id)
        if terminal_callback:
            self.add_generation_task_terminal_callback(task_id, terminal_callback)
        self._generation_queue.put_nowait(
            GenerationQueueItem(task_id=task_id, coro_factory=coro_factory)
        )
        return True

    def load_generation_history(
        self,
        usage_manager: Any | None = None,
        *,
        resume_tasks_on_reload: bool = False,
        resume_max_age_minutes: int = 60,
    ) -> list[GenerationTaskRecord]:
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
        restored_tasks: dict[str, GenerationTaskRecord] = {}
        resumable_records: list[GenerationTaskRecord] = []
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
        record: GenerationTaskRecord,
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

    def configure_generation_queue(self, *, max_queued_generation_tasks: int) -> None:
        """Update generation queue capacity for newly submitted tasks.

        Args:
            max_queued_generation_tasks: Maximum number of queued, not-running tasks.
        """
        self._max_queued_generation_tasks = max(1, max_queued_generation_tasks)

    def _queued_generation_task_count(self) -> int:
        """Return the number of queued generation tasks that are still active."""
        return sum(
            1
            for record in self._generation_tasks.values()
            if record.status == GenerationTaskStatus.QUEUED
        )

    def _save_generation_tasks(
        self, changed: GenerationTaskRecord | None = None
    ) -> None:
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
        recovery_records: list[GenerationTaskRecord] = []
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
                        prompt_summary="",
                        message="",
                        error="",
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

    def _mark_unfinished_generation_items(
        self,
        record: GenerationTaskRecord,
        *,
        status: GenerationTaskItemStatus,
        error: str = "",
    ) -> None:
        """Mark pending or running sub-requests with a final item status."""
        safe_error = (
            safe_log_error_body(
                error,
                TASK_ITEM_ERROR_MAX_CHARS,
                field_limit=TASK_ITEM_ERROR_MAX_CHARS,
            )
            if error
            else ""
        )
        for item in record.items.values():
            if item.status not in ACTIVE_GENERATION_ITEM_STATUSES:
                continue
            item.status = status
            if safe_error and not item.error:
                item.error = safe_error

    def _enter_generation_terminal_status(
        self,
        task_id: str,
        status: GenerationTaskStatus,
        *,
        message: str,
        error: str = "",
        result_count: int = 0,
        result_paths: list[str] | None = None,
    ) -> GenerationTaskRecord | None:
        """Move a task into terminal state exactly once."""
        record = self._generation_tasks.get(task_id)
        if not record or record.status in TERMINAL_GENERATION_STATUSES:
            return None

        record.status = status
        record.finished_at = record.finished_at or datetime.now()
        record.message = safe_log_error_body(message, 300)
        record.error = (
            safe_log_error_body(
                error,
                TASK_ERROR_MAX_CHARS,
                field_limit=TASK_ERROR_MAX_CHARS,
            )
            if error
            else ""
        )
        record.pending_paths.clear()
        record.runtime.approved = ()
        record.result_paths = (
            list(result_paths or []) if status == GenerationTaskStatus.SUCCEEDED else []
        )
        final_result_count = (
            result_count or record.result_count or len(record.result_paths)
        )
        record.result_count = max(0, final_result_count)

        if status == GenerationTaskStatus.CANCELLED:
            self._mark_unfinished_generation_items(
                record,
                status=GenerationTaskItemStatus.CANCELLED,
                error=message,
            )
        elif status == GenerationTaskStatus.FAILED:
            self._mark_unfinished_generation_items(
                record,
                status=GenerationTaskItemStatus.FAILED,
                error=record.error or message,
            )
        return record

    def mark_generation_task_running(self, task_id: str) -> None:
        """Mark a generation task as actively running."""
        record = self._generation_tasks.get(task_id)
        if not record or record.status == GenerationTaskStatus.CANCELLING:
            return
        if record.status in TERMINAL_GENERATION_STATUSES:
            return
        record.status = GenerationTaskStatus.RUNNING
        record.started_at = record.started_at or datetime.now()
        record.message = "任务运行中"
        logger.debug(
            f"{log_prefix('Task', task_id)} 生图任务开始运行: "
            f"排队={format_seconds(record.queued_seconds)}"
        )
        self._save_generation_tasks(record)

    def update_generation_task_references(
        self,
        task_id: str,
        *,
        reference_image_count: int,
    ) -> None:
        """Update prepared reference image metadata for a generation task."""
        record = self._generation_tasks.get(task_id)
        if not record or record.status in TERMINAL_GENERATION_STATUSES:
            return
        record.reference_image_count = max(0, reference_image_count)

    def update_generation_task_retry_status(
        self,
        task_id: str,
        *,
        current_index: int,
        retry_attempt: int,
        max_retry_attempts: int,
    ) -> None:
        """Update the currently running generation retry attempt."""
        record = self._generation_tasks.get(task_id)
        if not record or record.status in TERMINAL_GENERATION_STATUSES:
            return
        record.current_index = max(1, current_index)
        record.retry_attempt = max(0, retry_attempt)
        record.max_retry_attempts = max(0, max_retry_attempts)
        item = record.items.setdefault(
            record.current_index,
            GenerationTaskItem(
                index=record.current_index,
                status=GenerationTaskItemStatus.RUNNING,
            ),
        )
        item.status = GenerationTaskItemStatus.RUNNING
        item.retry_attempts = max(item.retry_attempts, record.retry_attempt)
        item.max_retry_attempts = max(
            item.max_retry_attempts, record.max_retry_attempts
        )

    def update_generation_task_item_result(
        self,
        task_id: str,
        *,
        index: int,
        status: str,
        result_count: int = 0,
        error: str = "",
    ) -> None:
        """Record per-request generation result details."""
        record = self._generation_tasks.get(task_id)
        if not record or record.status in TERMINAL_GENERATION_STATUSES:
            return
        safe_index = max(1, index)
        item = record.items.setdefault(
            safe_index,
            GenerationTaskItem(index=safe_index),
        )
        item.status = coerce_generation_item_status(status)
        item.result_count = max(0, result_count)
        item.error = (
            safe_log_error_body(
                error,
                TASK_ITEM_ERROR_MAX_CHARS,
                field_limit=TASK_ITEM_ERROR_MAX_CHARS,
            )
            if error
            else ""
        )

    def record_generation_task_output(
        self, task_id: str, path: str, *, counted: bool = True
    ) -> None:
        """Persist produced images so cancellation/restart charges partial output."""
        record = self._generation_tasks.get(task_id)
        if record and record.is_active:
            record.pending_paths.append(path)
            if counted:
                record.result_count += 1
            self._save_generation_tasks(record)

    def update_generation_task_progress(
        self,
        task_id: str,
        *,
        current_index: int,
        result_count: int,
        message: str,
    ) -> None:
        """Update image count progress for one generation task."""
        record = self._generation_tasks.get(task_id)
        if not record or record.status in TERMINAL_GENERATION_STATUSES:
            return
        record.current_index = max(1, current_index)
        record.result_count = max(0, result_count)
        record.message = message

    def mark_generation_task_cancelling(
        self,
        task_id: str,
        message: str = "正在取消任务",
    ) -> bool:
        """Move an active task into cancelling state.

        Args:
            task_id: Generation task ID to cancel.
            message: User-facing cancellation progress message.

        Returns:
            Whether the task was changed to cancelling state.
        """
        record = self._generation_tasks.get(task_id)
        if not record or record.status in TERMINAL_GENERATION_STATUSES:
            return False
        if record.status == GenerationTaskStatus.CANCELLING:
            return True
        record.status = GenerationTaskStatus.CANCELLING
        record.message = message
        return True

    def claim_delivery(self, record, paths, *, resend=False):
        """Single event loop, no await between testing and claiming."""
        if self.get_generation_task(record.task_id) is not record:
            return []
        allowed = record.runtime.approved if record.is_active else record.result_paths
        claimed = [
            p
            for p in dict.fromkeys(paths)
            if p in allowed
            and p not in record.runtime.in_flight
            and (resend or p not in record.sending_paths)
            and (resend or p not in record.delivered_paths)
        ]
        if claimed:
            previous = list(record.sending_paths)
            record.sending_paths.extend(
                p for p in claimed if p not in record.sending_paths
            )
            record.runtime.in_flight.update(claimed)
            record.delivery_receipts.append(
                DeliveryReceipt(
                    paths=claimed,
                    state="sending",
                    resend=resend,
                    at=datetime.now().isoformat(),
                )
            )
            try:
                self._save_generation_tasks(record)
            except Exception:
                record.sending_paths = previous
                record.runtime.in_flight.difference_update(claimed)
                record.delivery_receipts.pop()
                raise
        return claimed

    def confirm_delivery(self, record, paths, *, sent):
        record.runtime.in_flight.difference_update(paths)
        for path in paths:
            record.sending_paths.remove(path)
        for receipt in reversed(record.delivery_receipts):
            if receipt.paths == paths and receipt.state == "sending":
                receipt.state = "sent" if sent else "failed"
                receipt.at = datetime.now().isoformat()
                break
        if sent:
            self.mark_generation_task_delivered(record.task_id, paths=paths)
        else:
            self._save_generation_tasks(record)

    def mark_generation_task_delivered(
        self,
        task_id: str,
        *,
        paths: list[str] | None = None,
    ) -> GenerationTaskRecord | None:
        """Record that a finished task result has reached the user.

        Args:
            task_id: Generation task ID whose result was delivered.
            paths: Image paths delivered to the user. Defaults to the task result
                paths so successful tasks keep a delivery trail.

        Returns:
            The updated record, or ``None`` when the task is unknown.

        """
        record = self._generation_tasks.get(task_id)
        if not record:
            return None
        record.delivered = True
        record.delivered_at = record.delivered_at or datetime.now()
        delivered_paths = record.result_paths if paths is None else paths
        for path in delivered_paths:
            if path not in record.delivered_paths:
                record.delivered_paths.append(path)
        self._save_generation_tasks(record)
        return record

    def mark_generation_task_succeeded(
        self,
        task_id: str,
        *,
        result_count: int = 0,
        result_paths: list[str] | None = None,
        message: str = "任务已完成",
    ) -> None:
        """Mark a generation task as successful."""
        record = self._enter_generation_terminal_status(
            task_id,
            GenerationTaskStatus.SUCCEEDED,
            message=message,
            result_count=result_count,
            result_paths=result_paths,
        )
        if not record:
            return
        logger.info(
            f"{log_prefix('Task', task_id)} "
            + format_log_event(
                "任务完成",
                来源=safe_log_text(record.source),
                用时=_task_elapsed(record),
                结果=f"{record.result_count}张",
            )
        )
        self._save_generation_tasks_after_completion(record)
        self._notify_generation_task_terminal(task_id)

    def mark_generation_task_failed(self, task_id: str, error: str) -> None:
        """Mark a generation task as failed."""
        record = self._enter_generation_terminal_status(
            task_id,
            GenerationTaskStatus.FAILED,
            message="任务失败",
            error=error,
        )
        if not record:
            return
        logger.warning(
            f"{log_prefix('Task', task_id)} "
            + format_log_event("任务失败", 摘要=_task_failure_summary(record))
        )
        if record.error:
            # The summary line is capped for readability; log the retained error
            # separately so the log alone is enough to diagnose the failure.
            logger.warning(f"{log_prefix('Task', task_id)} 错误详情: {record.error}")
        self._save_generation_tasks_after_completion(record)
        self._notify_generation_task_terminal(task_id)

    def mark_generation_task_cancelled(
        self, task_id: str, reason: str = "任务已取消"
    ) -> None:
        """Mark a generation task as cancelled."""
        record = self._enter_generation_terminal_status(
            task_id,
            GenerationTaskStatus.CANCELLED,
            message=reason,
        )
        if not record:
            return
        logger.info(
            f"{log_prefix('Task', task_id)} "
            + format_log_event(
                "任务取消",
                用时=_task_elapsed(record),
                原因=format_optional(reason),
            )
        )
        self._save_generation_tasks_after_completion(record)
        self._notify_generation_task_terminal(task_id)

    def mark_generation_task_quota_settled(self, task_id: str) -> None:
        """Mark that the task's reserved quota has been settled."""
        if record := self._generation_tasks.get(task_id):
            record.quota_settled = True
            record.quota_released = True
            self._save_generation_tasks_after_completion(record)

    def mark_unfinished_generation_task_items_cancelled(
        self,
        task_id: str,
        reason: str = "任务已取消",
    ) -> None:
        """Mark pending or running sub-requests as cancelled."""
        record = self._generation_tasks.get(task_id)
        if not record:
            return
        self._mark_unfinished_generation_items(
            record,
            status=GenerationTaskItemStatus.CANCELLED,
            error=reason,
        )

    def get_generation_task(self, task_id: str) -> GenerationTaskRecord | None:
        """Return a tracked image generation task by id."""
        return self._generation_tasks.get(task_id)

    def list_generation_tasks(
        self,
        *,
        unified_msg_origin: str | None = None,
        include_finished: bool = True,
        limit: int = 10,
    ) -> list[GenerationTaskRecord]:
        """List tracked generation tasks from newest to oldest."""
        tasks = list(reversed(self._generation_tasks.values()))
        if unified_msg_origin is not None:
            tasks = [t for t in tasks if t.unified_msg_origin == unified_msg_origin]
        if not include_finished:
            tasks = [t for t in tasks if t.is_active]
        return tasks[: max(1, limit)]

    def cancel_generation_task(
        self,
        task_id: str,
        *,
        unified_msg_origin: str | None = None,
    ) -> tuple[bool, str]:
        """Request cancellation for one generation task."""
        record = self._generation_tasks.get(task_id)
        if not record:
            return False, f"❌ 任务不存在: {task_id}"
        if (
            unified_msg_origin is not None
            and record.unified_msg_origin != unified_msg_origin
        ):
            return False, "❌ 不能取消其他会话的生图任务"
        if record.status == GenerationTaskStatus.CANCELLING:
            return True, f"⏳ 任务正在取消中: {task_id}"
        if not record.is_active:
            return False, f"❌ 任务已结束，当前状态: {record.status_label}"

        self.mark_generation_task_cancelling(task_id)
        logger.debug(f"{log_prefix('Task', task_id)} 收到取消生图任务请求")
        if record.runtime.task and not record.runtime.task.done():
            record.runtime.task.cancel()
            warning = (
                "（仅请求停止本地等待，远端可能继续运行，请查看任务详情）"
                if record.remote_status()
                else ""
            )
            return True, f"✅ 已请求取消任务: {task_id}{warning}"

        self.mark_generation_task_cancelled(task_id)
        return True, f"✅ 任务已取消: {task_id}"

    @staticmethod
    def _needs_quota_recovery(record: GenerationTaskRecord) -> bool:
        return bool(
            (
                record.quota_scopes
                or record.reserved_count
                or (record.quota_version == 1 and record.usage_scope)
            )
            and not record.quota_settled
            and not record.quota_released
        )

    def _must_keep_quota_record(self, record: GenerationTaskRecord) -> bool:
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

    def _discard_generation_task_bookkeeping(self, task_id: str) -> None:
        """Discard callbacks, waiters, and notification records for one task."""
        self._generation_terminal_callbacks.pop(task_id, None)
        self._generation_done_callbacks.pop(task_id, None)
        self._generation_done_events.pop(task_id, None)
        self._generation_terminal_notifying.discard(task_id)
        self._generation_terminal_notified.discard(task_id)
        self._generation_notification_tasks.pop(task_id, None)
