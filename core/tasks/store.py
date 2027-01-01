from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from astrbot.api import logger

from ..shared.constants import TASK_ERROR_MAX_CHARS, TASK_ITEM_ERROR_MAX_CHARS
from ..shared.logging import log_prefix, safe_log_error_body, safe_log_text
from ..shared.types import ResolvedRequest
from .models import (
    DeliveryReceipt,
    GenerationAttempt,
    GenerationTask,
    GenerationTaskItem,
    GenerationTaskStatus,
    coerce_generation_item_status,
)

LOG = log_prefix("GenerationTaskStore")


class GenerationTaskStore:
    """Persist and restore generation task records."""

    def __init__(self, persistence_file: str | Path | None = None):
        """Initialize the generation task store.

        Args:
            persistence_file: JSON file used for persisted task metadata.
        """
        self._persistence_file = Path(persistence_file) if persistence_file else None

        self._snapshot_id = None
        self._pending_ids: set[str] = set()
        self._snapshot_ids: set[str] = set()

    @property
    def _pending_file(self) -> Path:
        assert self._persistence_file
        return self._persistence_file.with_name(
            self._persistence_file.name + ".pending"
        )

    def _clear_pending(self):
        self._pending_ids.clear()
        try:
            self._pending_file.unlink(missing_ok=True)
        except OSError:
            # The next snapshot has a fresh ID. An obsolete overlay cannot reappear.
            logger.warning("%s 无法清理旧任务增量文件", LOG, exc_info=True)

    def clear(self) -> None:
        """Remove a recovery file after its records have been saved or settled."""
        if self._persistence_file:
            try:
                self._persistence_file.unlink(missing_ok=True)
                self._snapshot_id = None
                self._clear_pending()
            except OSError:
                logger.warning("%s 清理生图额度恢复文件失败", LOG, exc_info=True)

    def load(self) -> list[GenerationTask]:
        """Load persisted generation task history from disk.

        Returns:
            Restored task records. Invalid records are skipped.
        """
        if not self._persistence_file:
            return []
        self._snapshot_id = None
        self._pending_ids.clear()
        persistence_file = self._persistence_file
        if not persistence_file.exists():
            return []

        payload = json.loads(persistence_file.read_text(encoding="utf-8-sig"))
        if payload.get("schema_version") != 2:
            raise ValueError("任务快照需要迁移或版本过高")
        raw_tasks = payload["tasks"]
        records: list[GenerationTask] = []
        for raw_record in raw_tasks:
            if not isinstance(raw_record, dict):
                continue
            record = self.record_from_dict(raw_record)
            if record:
                records.append(record)
        self._snapshot_id = (
            payload.get("snapshot_id") if isinstance(payload, dict) else None
        )
        self._snapshot_ids = {r.task_id for r in records}
        if self._snapshot_id and self._pending_file.exists():
            # Do not resume from stale state if the latest delivery or billing
            # checkpoint cannot be read. Keep both files for recovery.
            with self._pending_file.open(encoding="utf-8") as handle:
                pending = json.load(handle)
            if pending.get("schema_version") != 2:
                raise ValueError("任务增量版本不受支持")
            if pending["snapshot_id"] == self._snapshot_id:
                merged = {r.task_id: r for r in records}
                for raw in pending["tasks"]:
                    changed = self.record_from_dict(raw)
                    if not changed or changed.task_id not in merged:
                        raise ValueError("任务增量记录无效，请检查历史文件")
                    merged[changed.task_id] = changed
                    self._pending_ids.add(changed.task_id)
                return list(merged.values())
        return records

    def checkpoint(
        self, record: GenerationTask, records: dict[str, GenerationTask]
    ) -> None:
        """Update an existing task. Insertions and removals always use save()."""
        if not self._persistence_file:
            return
        ids = self._pending_ids | {record.task_id}
        if (
            not self._snapshot_id
            or len(ids) > 32
            or not ids.issubset(self._snapshot_ids)
            or not all(key in records for key in ids)
            or not self._persistence_file.exists()
        ):
            self.save(list(records.values()))
            return
        self._write(
            self._pending_file, self._snapshot_id, [records[key] for key in ids]
        )
        self._pending_ids = ids

    def save(self, records: list[GenerationTask]) -> None:
        """Replace the full snapshot before invalidating previous checkpoints."""
        if not self._persistence_file:
            return
        snapshot_id = uuid4().hex
        self._write(self._persistence_file, snapshot_id, records)
        self._snapshot_id = snapshot_id
        self._snapshot_ids = {r.task_id for r in records}
        self._clear_pending()

    def _write(self, target_file, snapshot_id, records):
        payload = {
            "schema_version": 2,
            "snapshot_id": snapshot_id,
            "updated_at": datetime.now().isoformat(),
            "tasks": [self.record_to_dict(record) for record in records],
        }
        temp_file = target_file.with_name(f"{target_file.name}.tmp")
        try:
            target_file.parent.mkdir(parents=True, exist_ok=True)
            temp_file.write_text(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            os.replace(temp_file, target_file)
        except Exception:
            logger.exception(f"{LOG} 保存生图任务历史失败")
            try:
                temp_file.unlink(missing_ok=True)
            except OSError:
                logger.warning(f"{LOG} 清理任务历史临时文件失败")
            raise

    def record_to_dict(self, record: GenerationTask) -> dict[str, Any]:
        """Convert a generation task record to JSON-safe metadata.

        Args:
            record: Task record to serialize.

        Returns:
            JSON-safe metadata dictionary.
        """
        return {
            "task_id": record.task_id,
            "source": record.source,
            "unified_msg_origin": record.unified_msg_origin,
            "conversation_id": record.conversation_id,
            "prompt_summary": record.prompt_summary,
            "prompt": record.prompt or "",
            "optimized_prompt": record.optimized_prompt,
            "prompt_optimization_status": record.prompt_optimization_status,
            "user_prompt": record.user_prompt or "",
            "reference_image_count": record.reference_image_count,
            "requested_count": record.requested_count,
            "result_count": record.result_count,
            "aspect_ratio": record.aspect_ratio,
            "resolution": record.resolution,
            "model": record.model,
            "provider_id": record.provider_id,
            # The task-level snapshot always describes the primary channel.
            "native_size": record.primary.native_size if record.primary else "",
            "effective_negative_prompt": record.primary.negative_prompt
            if record.primary
            else None,
            "effective_parameters": record.primary.parameters
            if record.primary
            else None,
            "model_locked": record.model_locked,
            "route_scope": record.route_scope,
            "route_id": record.route_id,
            "route_path": list(record.route_path),
            "requested_pixels": record.requested_pixels,
            "strict_edit": record.strict_edit,
            "remote_jobs": record.remote_jobs,
            "preset": record.preset,
            "preset_label": record.preset_label,
            "status": record.status.value,
            "message": record.message,
            "error": record.error,
            "error_code": record.error_code,
            "error_retryable": record.error_retryable,
            "billing_status": record.billing_status,
            "created_at": self._datetime_to_str(record.created_at),
            "started_at": self._datetime_to_str(record.started_at),
            "finished_at": self._datetime_to_str(record.finished_at),
            "pending_paths": list(record.pending_paths) if record.is_active else [],
            "delivery_receipts": [
                vars(receipt).copy() for receipt in record.delivery_receipts
            ],
            "sending_paths": list(record.sending_paths),
            "used_models": list(record.used_models),
            "result_paths": [a.path for a in record.artifacts],
            "delivered": record.delivered,
            "delivered_at": self._datetime_to_str(record.delivered_at),
            "delivered_paths": list(record.delivered_paths),
            "failure_notification_sent": record.failure_notification_sent,
            "failure_notification_status": record.failure_notification_status,
            "current_index": record.current_index,
            "retry_attempt": record.retry_attempt,
            "max_retry_attempts": record.max_retry_attempts,
            "items": [
                self.item_to_dict(item)
                for item in sorted(record.items.values(), key=lambda item: item.index)
            ],
            "usage_scope": record.usage_scope,
            "quota_version": record.quota_version,
            "sender_id": record.sender_id,
            "quota_caller_type": record.quota_caller_type,
            "quota_scopes": dict(record.quota_scopes),
            "quota_exempt": record.quota_exempt,
            "quota_usage_summary": record.quota_usage_summary,
            "reserved_count": record.reserved_count,
            "quota_date": record.quota_date,
            "is_usage_limit_admin": record.is_usage_limit_admin,
            "quota_released": record.quota_released,
            "quota_state_unknown": record.quota_state_unknown,
            "quota_settled": record.quota_settled,
            "auto_send": record.auto_send,
            "negative_prompt": record.negative_prompt,
            "parameters": record.parameters,
            "gif_requested": record.gif_requested,
            "reference_image_paths": list(record.reference_image_paths),
            "wakeup_meta": dict(record.wakeup_meta) if record.wakeup_meta else {},
        }

    def item_to_dict(self, item: GenerationTaskItem) -> dict[str, Any]:
        """Convert one generation sub-request item to JSON-safe metadata.

        Args:
            item: Sub-request item to serialize.

        Returns:
            JSON-safe metadata dictionary.
        """
        return {
            "index": item.index,
            "attempts": [vars(a).copy() for a in item.attempts],
            "status": item.status.value,
            "result_count": item.result_count,
            "error": item.error,
            "error_code": item.error_code,
            "retryable": item.retryable,
            "retry_attempts": item.retry_attempts,
            "max_retry_attempts": item.max_retry_attempts,
        }

    def record_from_dict(
        self,
        raw_record: dict[str, Any],
    ) -> GenerationTask | None:
        """Restore one generation task record from persisted metadata.

        Args:
            raw_record: Raw persisted record dictionary.

        Returns:
            Restored record, or ``None`` when the input is invalid.
        """
        task_id = str(raw_record.get("task_id") or "").strip()
        if not task_id:
            return None
        requested_count = self._safe_int(raw_record.get("requested_count"), 1, 1)
        try:
            status = GenerationTaskStatus(str(raw_record.get("status") or "failed"))
        except ValueError:
            status = GenerationTaskStatus.FAILED

        raw_failure_sent = raw_record.get("failure_notification_sent")
        legacy_delivered = bool(raw_record.get("delivered", False))
        if isinstance(raw_failure_sent, bool):
            failure_notification_sent = raw_failure_sent
        else:
            failure_notification_sent = (
                status == GenerationTaskStatus.FAILED and legacy_delivered
            )
        failure_notification_status = str(
            raw_record.get("failure_notification_status") or ""
        ).strip()
        if not failure_notification_status and failure_notification_sent:
            failure_notification_status = "sent"
        raw_retryable = raw_record.get("error_retryable")
        error_retryable = raw_retryable if isinstance(raw_retryable, bool) else None

        return GenerationTask(
            task_id=task_id,
            source=str(raw_record.get("source") or "历史记录"),
            unified_msg_origin=str(raw_record.get("unified_msg_origin") or ""),
            conversation_id=str(raw_record.get("conversation_id") or "").strip(),
            prompt_summary=safe_log_text(raw_record.get("prompt_summary") or "", 80),
            prompt=str(raw_record.get("prompt") or ""),
            optimized_prompt=str(raw_record.get("optimized_prompt") or ""),
            prompt_optimization_status=str(
                raw_record.get("prompt_optimization_status") or ""
            ),
            user_prompt=str(raw_record.get("user_prompt") or ""),
            reference_image_count=self._safe_int(
                raw_record.get("reference_image_count"),
                0,
                0,
            ),
            requested_count=requested_count,
            aspect_ratio=str(raw_record.get("aspect_ratio") or ""),
            resolution=str(raw_record.get("resolution") or ""),
            remote_jobs=raw_record.get("remote_jobs") or {},
            provider_id=str(raw_record.get("provider_id") or ""),
            primary=ResolvedRequest(
                raw_record.get("native_size") or "",
                raw_record.get("effective_negative_prompt"),
                raw_record["effective_parameters"],
            )
            if raw_record.get("effective_parameters") is not None
            else None,
            model_locked=bool(raw_record.get("model_locked")),
            route_scope=str(
                raw_record.get("route_scope")
                or ("pinned" if raw_record.get("model_locked") else "configured")
            ),
            route_id=str(raw_record.get("route_id") or ""),
            route_path=tuple(self._safe_str_list(raw_record.get("route_path"))),
            requested_pixels=str(raw_record.get("requested_pixels") or ""),
            strict_edit=bool(raw_record.get("strict_edit")),
            model=str(raw_record.get("model") or ""),
            preset=(
                str(raw_record.get("preset")) if raw_record.get("preset") else None
            ),
            preset_label=str(raw_record.get("preset_label") or "预设"),
            status=status,
            created_at=self._str_to_datetime(raw_record.get("created_at"))
            or datetime.now(),
            started_at=self._str_to_datetime(raw_record.get("started_at")),
            finished_at=self._str_to_datetime(raw_record.get("finished_at")),
            message=safe_log_error_body(raw_record.get("message") or "", 300),
            # Provider error bodies are the only place the Page can show what went
            # wrong, so keep the readable message instead of the log-sized snippet.
            error=safe_log_error_body(
                raw_record.get("error") or "",
                TASK_ERROR_MAX_CHARS,
                field_limit=TASK_ERROR_MAX_CHARS,
            ),
            error_code=str(raw_record.get("error_code") or "").strip(),
            error_retryable=error_retryable,
            billing_status=str(raw_record.get("billing_status") or "").strip(),
            result_count=self._safe_int(raw_record.get("result_count"), 0, 0),
            result_paths=self._safe_str_list(raw_record.get("result_paths"))
            if status == GenerationTaskStatus.SUCCEEDED
            else [],
            pending_paths=self._safe_str_list(raw_record.get("pending_paths"))
            if status
            in {
                GenerationTaskStatus.RUNNING,
                GenerationTaskStatus.QUEUED,
                GenerationTaskStatus.CANCELLING,
            }
            else [],
            delivery_receipts=[
                DeliveryReceipt(
                    self._safe_str_list(r.get("paths")),
                    str(r.get("state", "unknown")),
                    str(r.get("at", "")),
                )
                for r in raw_record.get("delivery_receipts") or []
                if isinstance(r, dict)
            ],
            sending_paths=self._safe_str_list(raw_record.get("sending_paths")),
            used_models=self._safe_str_list(raw_record.get("used_models")),
            delivered=legacy_delivered,
            delivered_at=self._str_to_datetime(raw_record.get("delivered_at")),
            delivered_paths=self._safe_str_list(raw_record.get("delivered_paths"))
            if status == GenerationTaskStatus.SUCCEEDED
            else [],
            failure_notification_sent=failure_notification_sent,
            failure_notification_status=failure_notification_status,
            current_index=self._safe_int(raw_record.get("current_index"), 0, 0),
            retry_attempt=self._safe_int(raw_record.get("retry_attempt"), 0, 0),
            max_retry_attempts=self._safe_int(
                raw_record.get("max_retry_attempts"),
                0,
                0,
            ),
            items=self.items_from_raw(
                raw_record.get("items"),
                requested_count,
            ),
            usage_scope=str(raw_record.get("usage_scope") or ""),
            quota_version=self._safe_int(raw_record.get("quota_version"), 1, 1),
            sender_id=str(raw_record.get("sender_id") or ""),
            quota_caller_type=str(raw_record.get("quota_caller_type") or "legacy"),
            quota_scopes={
                str(k): str(v)
                for k, v in (raw_record.get("quota_scopes") or {}).items()
                if k in {"group", "private", "session", "user"}
                and isinstance(v, str)
                and v
            }
            if isinstance(raw_record.get("quota_scopes", {}), dict)
            else {},
            quota_exempt=bool(raw_record.get("quota_exempt", False)),
            quota_usage_summary=str(raw_record.get("quota_usage_summary") or ""),
            reserved_count=self._safe_int(raw_record.get("reserved_count"), 0, 0),
            quota_date=str(raw_record.get("quota_date") or "").strip(),
            is_usage_limit_admin=bool(raw_record.get("is_usage_limit_admin", False)),
            quota_released=bool(raw_record.get("quota_released", False)),
            quota_state_unknown=bool(raw_record.get("quota_state_unknown")),
            quota_settled=bool(raw_record.get("quota_settled", False)),
            auto_send=bool(raw_record.get("auto_send", True)),
            negative_prompt=raw_record.get("negative_prompt"),
            parameters=raw_record.get("parameters", {}),
            gif_requested=bool(raw_record.get("gif_requested", False)),
            reference_image_paths=self._safe_str_list(
                raw_record.get("reference_image_paths")
            ),
            wakeup_meta=(
                dict(raw_record.get("wakeup_meta") or {})
                if isinstance(raw_record.get("wakeup_meta"), dict)
                else {}
            ),
        )

    def items_from_raw(
        self,
        raw_items: Any,
        requested_count: int,
    ) -> dict[int, GenerationTaskItem]:
        """Restore sub-request items from a list.

        Args:
            raw_items: Raw persisted item list.
            requested_count: Requested sub-request count used to fill missing items.

        Returns:
            Mapping from sub-request index to restored item metadata.
        """
        items: dict[int, GenerationTaskItem] = {}
        for raw_item in raw_items or []:
            if not isinstance(raw_item, dict):
                continue
            index = self._safe_int(raw_item.get("index"), 0, 1)
            if index <= 0:
                continue
            items[index] = GenerationTaskItem(
                index=index,
                attempts=[
                    GenerationAttempt(
                        str(a.get("model", "")),
                        str(a.get("native_size", "")),
                        "interrupted"
                        if a.get("state") == "running"
                        else str(a.get("state", "unknown")),
                        a.get("output_sizes", []),
                        a.get("negative_prompt"),
                        a.get("parameters", {}),
                    )
                    for a in raw_item.get("attempts") or []
                    if isinstance(a, dict)
                ],
                status=coerce_generation_item_status(raw_item.get("status")),
                result_count=self._safe_int(raw_item.get("result_count"), 0, 0),
                error=safe_log_error_body(
                    raw_item.get("error") or "",
                    TASK_ITEM_ERROR_MAX_CHARS,
                    field_limit=TASK_ITEM_ERROR_MAX_CHARS,
                ),
                error_code=str(raw_item.get("error_code") or "").strip(),
                retryable=(
                    raw_item.get("retryable")
                    if isinstance(raw_item.get("retryable"), bool)
                    else None
                ),
                retry_attempts=self._safe_int(raw_item.get("retry_attempts"), 0, 0),
                max_retry_attempts=self._safe_int(
                    raw_item.get("max_retry_attempts"),
                    0,
                    0,
                ),
            )

        for index in range(1, max(1, requested_count) + 1):
            items.setdefault(index, GenerationTaskItem(index=index))
        return items

    def _datetime_to_str(self, value: datetime | None) -> str | None:
        """Serialize a datetime to ISO text."""
        return value.isoformat() if value else None

    def _str_to_datetime(self, value: Any) -> datetime | None:
        """Parse an ISO datetime string defensively."""
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None

    def _safe_int(self, value: Any, default: int, minimum: int) -> int:
        """Coerce a value to int and clamp it to a minimum."""
        if isinstance(value, bool):
            return default
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        return max(minimum, parsed)

    def _safe_str_list(self, value: Any) -> list[str]:
        """Return only string entries from a persisted list."""
        if not isinstance(value, list):
            return []
        return [str(item) for item in value if isinstance(item, str) and item]
