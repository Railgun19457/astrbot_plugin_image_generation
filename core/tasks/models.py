from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any

from ..shared.types import ResolvedRequest

if TYPE_CHECKING:
    from ..adapters.generator import ImageGenerator


class GenerationTaskStatus(str, Enum):
    """Lifecycle states for image generation tasks."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"


class GenerationTaskItemStatus(str, Enum):
    """Lifecycle states for one generation sub-request."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class GenerationTaskCreationError(Exception):
    """Error raised when a generation task cannot be accepted."""

    def __init__(self, code: str, message: str):
        """Initialize a generation task creation error.

        Args:
            code: Stable machine-readable error code.
            message: User-facing error message.
        """
        super().__init__(message)
        self.code = code
        self.message = message


ACTIVE_GENERATION_STATUSES = {
    GenerationTaskStatus.QUEUED,
    GenerationTaskStatus.RUNNING,
    GenerationTaskStatus.CANCELLING,
}

TERMINAL_GENERATION_STATUSES = {
    GenerationTaskStatus.SUCCEEDED,
    GenerationTaskStatus.FAILED,
    GenerationTaskStatus.CANCELLED,
}

ACTIVE_GENERATION_ITEM_STATUSES = {
    GenerationTaskItemStatus.PENDING,
    GenerationTaskItemStatus.RUNNING,
}

GENERATION_TASK_STATUS_LABELS = {
    GenerationTaskStatus.QUEUED: "排队中",
    GenerationTaskStatus.RUNNING: "运行中",
    GenerationTaskStatus.SUCCEEDED: "已完成",
    GenerationTaskStatus.FAILED: "失败",
    GenerationTaskStatus.CANCELLING: "取消中",
    GenerationTaskStatus.CANCELLED: "已取消",
}


@dataclass
class GenerationAttempt:
    """One model invocation, including any adapter-internal retries."""

    model: str
    native_size: str
    state: str = "running"
    output_sizes: list[str] = field(default_factory=list)
    negative_prompt: str | None = None
    parameters: dict = field(default_factory=dict)


@dataclass
class GenerationTaskItem:
    """Per-request generation result metadata."""

    index: int
    status: GenerationTaskItemStatus = GenerationTaskItemStatus.PENDING
    result_count: int = 0
    error: str = ""
    error_code: str = ""
    retryable: bool | None = None
    attempts: list[GenerationAttempt] = field(default_factory=list)
    retry_attempts: int = 0
    max_retry_attempts: int = 0


@dataclass(frozen=True)
class GenerationQueueItem:
    """Queued generation task entry."""

    task_id: str
    coro_factory: Callable[[], Coroutine[Any, Any, Any]]


@dataclass
class TaskRuntime:
    # Bound only while queued/running. Never serialize provider credentials.
    fallback_channels: tuple[tuple[str, str, ImageGenerator, dict], ...] | None = None
    task: asyncio.Task | None = None
    failure_notice_started: bool = False
    caller_cancel_confirmed: bool = False
    approved: tuple[str, ...] = ()
    in_flight: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class GeneratedArtifact:
    artifact_id: str
    path: str
    delivery: str


@dataclass
class DeliveryReceipt:
    paths: list[str]
    state: str
    at: str


@dataclass(frozen=True)
class TaskItemSnapshot:
    index: int
    status: GenerationTaskItemStatus
    result_count: int
    error: str
    retry_attempts: int
    max_retry_attempts: int
    error_code: str = ""
    retryable: bool | None = None


@dataclass(frozen=True)
class TaskSnapshot:
    """Immutable result fields for tools, pages and service projections."""

    task_id: str
    status: GenerationTaskStatus
    model: str
    requested_count: int
    result_count: int
    artifacts: tuple[GeneratedArtifact, ...]
    stats: tuple[tuple[str, int], ...]
    source: str
    status_label: str
    is_active: bool
    aspect_ratio: str
    resolution: str
    reference_image_count: int
    preset: str | None
    preset_label: str
    prompt_summary: str
    started_at: datetime | None
    duration_seconds: float | None
    queued_seconds: float
    delivered: bool
    message: str
    error: str
    delivered_count: int
    items: tuple[TaskItemSnapshot, ...]
    user_prompt: str = ""
    error_code: str = ""
    error_retryable: bool | None = None
    billing_status: str = ""
    failure_notification_sent: bool = False
    failure_notification_status: str = ""
    delivery_mode: str = ""

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(a.path for a in self.artifacts)


@dataclass
class GenerationTask:
    """In-memory metadata for one image generation task."""

    task_id: str
    source: str
    unified_msg_origin: str
    prompt_summary: str
    reference_image_count: int
    requested_count: int
    aspect_ratio: str
    resolution: str
    conversation_id: str = ""
    model: str = ""
    primary: ResolvedRequest | None = None
    provider_id: str = ""
    model_locked: bool = False
    route_scope: str = "configured"
    route_id: str = ""
    route_path: tuple[str, ...] = ()
    requested_pixels: str = ""

    strict_edit: bool = False
    remote_jobs: dict[str, dict] = field(default_factory=dict)

    prompt: str = ""
    optimized_prompt: str = ""
    prompt_optimization_status: str = ""
    user_prompt: str = ""
    preset: str | None = None
    preset_label: str = "预设"
    status: GenerationTaskStatus = GenerationTaskStatus.QUEUED
    created_at: datetime = field(default_factory=datetime.now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    message: str = "任务已提交"
    error: str = ""
    error_code: str = ""
    error_retryable: bool | None = None
    billing_status: str = ""
    result_count: int = 0  # Primary generated images, excluding auxiliary files.
    result_paths: list[str] = field(default_factory=list)
    delivered: bool = False
    delivered_at: datetime | None = None
    delivered_paths: list[str] = field(default_factory=list)
    failure_notification_sent: bool = False
    failure_notification_status: str = ""
    current_index: int = 0
    retry_attempt: int = 0
    max_retry_attempts: int = 0
    items: dict[int, GenerationTaskItem] = field(default_factory=dict)
    usage_scope: str = ""
    quota_version: int = 1
    sender_id: str = ""
    quota_caller_type: str = "legacy"
    quota_scopes: dict[str, str] = field(default_factory=dict)
    quota_exempt: bool = False
    quota_usage_summary: str = ""
    reserved_count: int = 0
    quota_date: str = ""
    is_usage_limit_admin: bool = False
    quota_released: bool = False
    quota_state_unknown: bool = False
    quota_settled: bool = False
    auto_send: bool = True
    negative_prompt: str | None = None
    parameters: dict = field(default_factory=dict)
    gif_requested: bool = False
    reference_image_paths: list[str] = field(default_factory=list)
    wakeup_meta: dict[str, Any] = field(default_factory=dict)
    runtime: TaskRuntime = field(default_factory=TaskRuntime, repr=False, compare=False)
    pending_paths: list[str] = field(default_factory=list, repr=False)
    delivery_receipts: list[DeliveryReceipt] = field(default_factory=list)
    sending_paths: list[str] = field(default_factory=list)
    used_models: list[str] = field(default_factory=list)

    @property
    def effective(self) -> ResolvedRequest:
        """Summarize the first successful output in request order, never a failed primary."""
        for index in sorted(self.items):
            for attempt in self.items[index].attempts:
                if attempt.state == "succeeded":
                    return ResolvedRequest(
                        attempt.native_size, attempt.negative_prompt, attempt.parameters
                    )
        return self.primary or ResolvedRequest(
            self.requested_pixels, self.negative_prompt, self.parameters
        )

    @property
    def delivery_mode(self) -> str:
        """Return effective delivery mode preserved for this task."""
        mode = str(self.wakeup_meta.get("delivery_mode") or "").strip()
        if mode in {"direct", "agent", "silent", "none"}:
            return mode
        if self.wakeup_meta.get("agent_delivery") is True:
            return "agent"
        if self.auto_send:
            return "direct"
        return "none"

    @property
    def artifacts(self) -> tuple[GeneratedArtifact, ...]:
        """Only successful, audited output is publishable."""
        if self.status != GenerationTaskStatus.SUCCEEDED:
            return ()
        return tuple(
            GeneratedArtifact(
                f"{self.task_id}/{i}",
                path,
                "sent"
                if path in self.delivered_paths
                else "unknown"
                if path in self.sending_paths
                else "pending",
            )
            for i, path in enumerate(self.result_paths, 1)
        )

    def snapshot(self) -> TaskSnapshot:
        stats = self.request_stats
        return TaskSnapshot(
            self.task_id,
            self.status,
            self.model,
            self.requested_count,
            stats["result_count"],
            self.artifacts,
            tuple(stats.items()),
            source=self.source,
            status_label=self.status_label,
            is_active=self.is_active,
            aspect_ratio=self.aspect_ratio,
            resolution=self.resolution,
            reference_image_count=self.reference_image_count,
            preset=self.preset,
            preset_label=self.preset_label,
            prompt_summary=self.prompt_summary,
            started_at=self.started_at,
            duration_seconds=self.duration_seconds,
            queued_seconds=self.queued_seconds,
            delivered=self.delivered,
            message=self.message,
            error=self.error,
            delivered_count=len(self.delivered_paths),
            items=tuple(
                TaskItemSnapshot(
                    i.index,
                    i.status,
                    i.result_count,
                    i.error,
                    i.retry_attempts,
                    i.max_retry_attempts,
                    error_code=i.error_code,
                    retryable=i.retryable,
                )
                for i in self.items.values()
            ),
            user_prompt=self.user_prompt,
            error_code=self.error_code,
            error_retryable=self.error_retryable,
            billing_status=self.billing_status,
            failure_notification_sent=self.failure_notification_sent,
            failure_notification_status=self.failure_notification_status,
            delivery_mode=self.delivery_mode,
        )

    def remote_status(self):
        return {
            index: {
                field: value
                for field, value in job.items()
                if field
                in {"stage", "progress", "position", "eta", "updated", "submitted"}
            }
            for index, job in self.remote_jobs.items()
            if job
        }

    @property
    def is_active(self) -> bool:
        """Return whether the task can still change state."""
        return self.status in ACTIVE_GENERATION_STATUSES

    @property
    def status_label(self) -> str:
        """Return a user-facing status label."""
        return GENERATION_TASK_STATUS_LABELS.get(self.status, self.status.value)

    @property
    def duration_seconds(self) -> float | None:
        """Return active execution duration, excluding queued time."""
        if not self.started_at:
            return None
        end_time = self.finished_at or datetime.now()
        return max(0.0, (end_time - self.started_at).total_seconds())

    @property
    def queued_seconds(self) -> float:
        """Return time spent since creation."""
        end_time = self.started_at or self.finished_at or datetime.now()
        return max(0.0, (end_time - self.created_at).total_seconds())

    @property
    def request_stats(self) -> dict[str, int]:
        """Return normalized sub-request progress statistics."""
        statuses = [item.status for item in self.items.values()]
        succeeded = statuses.count(GenerationTaskItemStatus.SUCCEEDED)
        failed = statuses.count(GenerationTaskItemStatus.FAILED)
        cancelled = statuses.count(GenerationTaskItemStatus.CANCELLED)
        running = statuses.count(GenerationTaskItemStatus.RUNNING)
        pending = statuses.count(GenerationTaskItemStatus.PENDING)
        finished = succeeded + failed + cancelled
        total = max(self.requested_count, len(statuses))
        return {
            "total": total,
            "finished": finished,
            "succeeded": succeeded,
            "failed": failed,
            "cancelled": cancelled,
            "running": running,
            "pending": pending,
            "result_count": self.result_count or len(self.result_paths),
        }


def coerce_generation_item_status(value: Any) -> GenerationTaskItemStatus:
    """Coerce a raw item status value to a known enum value.

    Args:
        value: Raw item status from runtime or persisted history.

    Returns:
        A valid generation item status. Unknown values fall back to pending so
        unfinished legacy records remain visible.
    """
    try:
        return GenerationTaskItemStatus(str(value or "pending"))
    except ValueError:
        return GenerationTaskItemStatus.PENDING
