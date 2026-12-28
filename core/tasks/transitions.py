from __future__ import annotations

from datetime import datetime

from astrbot.api import logger

from ..shared.constants import (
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
    TERMINAL_GENERATION_STATUSES,
    GenerationTask,
    GenerationTaskItem,
    GenerationTaskItemStatus,
    GenerationTaskStatus,
    coerce_generation_item_status,
)


def _task_elapsed(record: GenerationTask) -> str:
    """Return a compact task timing summary for logs."""
    queued = record.queued_seconds
    duration = record.duration_seconds
    if duration is None:
        return f"排队={format_seconds(queued)}"
    return f"排队={format_seconds(queued)}，耗时={format_seconds(duration)}"


def _task_failure_summary(record: GenerationTask) -> str:
    """Return a compact failure summary for generation task logs."""
    return (
        f"来源={safe_log_text(record.source)}，"
        f"用户={mask_sensitive(record.unified_msg_origin)}，"
        f"数量={record.requested_count}张，"
        f"结果={record.result_count}张，"
        f"{_task_elapsed(record)}，"
        f"错误={record.error}"
    )


class TaskTransitionMixin:
    def _mark_unfinished_generation_items(
        self,
        record: GenerationTask,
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
        error_code: str = "",
        retryable: bool | None = None,
        billing_status: str = "",
        result_count: int = 0,
        result_paths: list[str] | None = None,
    ) -> GenerationTask | None:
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
        record.error_code = (
            str(error_code or "").strip()
            if status == GenerationTaskStatus.FAILED
            else ""
        )
        record.error_retryable = (
            retryable if status == GenerationTaskStatus.FAILED else None
        )
        record.billing_status = (
            str(billing_status or "").strip()
            if status == GenerationTaskStatus.FAILED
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
        error_code: str = "",
        retryable: bool | None = None,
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
        item.error_code = str(error_code or "").strip()
        item.retryable = retryable if isinstance(retryable, bool) else None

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

    def mark_generation_task_failed(
        self,
        task_id: str,
        error: str,
        *,
        error_code: str = "",
        retryable: bool | None = None,
        billing_status: str = "",
    ) -> None:
        """Mark a generation task as failed."""
        record = self._enter_generation_terminal_status(
            task_id,
            GenerationTaskStatus.FAILED,
            message="任务失败",
            error=error,
            error_code=error_code,
            retryable=retryable,
            billing_status=billing_status,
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
