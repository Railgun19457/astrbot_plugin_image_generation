from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

from astrbot.api import logger

from ..shared.constants import (
    DEFAULT_ENABLE_GENERATION_TASK_HISTORY,
    DEFAULT_GENERATION_TASK_HISTORY_LIMIT,
    DEFAULT_GENERATION_TASK_HISTORY_RETENTION_DAYS,
)
from ..shared.logging import (
    format_log_event,
    format_optional,
    log_prefix,
    mask_sensitive,
    safe_log_text,
)
from .history import TaskHistoryMixin
from .models import (
    GenerationQueueItem,
    GenerationTaskCreationError,
    GenerationTaskItem,
    GenerationTaskRecord,
    GenerationTaskStatus,
)
from .receipts import DeliveryReceiptMixin
from .runtime import (
    BackgroundTaskMixin,
    GenerationQueueRunnerMixin,
    GenerationTaskNotifierMixin,
)
from .store import GenerationTaskStore
from .transitions import TaskTransitionMixin

LOG = log_prefix("TaskManager")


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


GenerationTaskCallback = Callable[[GenerationTaskRecord], Any]
GenerationCoroutineFactory = Callable[[], Coroutine[Any, Any, Any]]


class TaskManager(
    TaskTransitionMixin,
    DeliveryReceiptMixin,
    TaskHistoryMixin,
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

    def _discard_generation_task_bookkeeping(self, task_id: str) -> None:
        """Discard callbacks, waiters, and notification records for one task."""
        self._generation_terminal_callbacks.pop(task_id, None)
        self._generation_done_callbacks.pop(task_id, None)
        self._generation_done_events.pop(task_id, None)
        self._generation_terminal_notifying.discard(task_id)
        self._generation_terminal_notified.discard(task_id)
        self._generation_notification_tasks.pop(task_id, None)
