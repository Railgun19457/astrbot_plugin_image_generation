"""One sender for commands, automatic completion and agent delivery."""

from __future__ import annotations

from dataclasses import dataclass, field

from astrbot.api import logger
from astrbot.api.event import MessageChain
from astrbot.api.star import Context

from ..config.manager import ConfigManager
from ..formatting.result import format_generation_failure_message
from ..shared.logging import log_prefix, safe_log_error_body
from ..tasks.models import GenerationTask, GenerationTaskStatus
from ..tasks.receipts import DeliveryReceipts

LOG = log_prefix("Delivery")


@dataclass
class DeliveryOutcome:
    """Per-path outcomes produced by one artifact delivery call."""

    sent_batches: int = 0
    sent_paths: list[str] = field(default_factory=list)
    already_sent_paths: list[str] = field(default_factory=list)
    in_flight_paths: list[str] = field(default_factory=list)
    unknown_paths: list[str] = field(default_factory=list)
    failed_paths: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class ResultSender:
    context: Context
    config_manager: ConfigManager
    receipts: DeliveryReceipts

    async def notify_failure(self, record: GenerationTask) -> None:
        """Notify once even when the background agent produces no reply."""
        if (
            record.status != GenerationTaskStatus.FAILED
            or record.failure_notification_sent
            or record.delivered
            or record.runtime.failure_notice_started
            or not record.unified_msg_origin
            or record.wakeup_meta.get("allow_send") is False
            or record.delivery_mode in {"silent", "none"}
            or not (
                record.auto_send
                or (
                    record.source == "LLM工具"
                    and record.delivery_mode == "agent"
                    and record.wakeup_meta.get("agent_delivery") is True
                )
            )
        ):
            return
        record.runtime.failure_notice_started = True
        error = record.error
        if error.startswith("任务执行异常"):
            error = f"任务执行异常，请联系管理员核查任务 {record.task_id}"
        message = format_generation_failure_message(error)
        try:
            sent = await self.context.send_message(
                record.unified_msg_origin, MessageChain().message(message)
            )
        except Exception as exc:
            logger.warning(
                f"{log_prefix('Task', record.task_id)} 发送失败通知异常: "
                f"{safe_log_error_body(exc, 160)}"
            )
            self.receipts.mark_failure_notification(record.task_id, sent=False)
            return
        self.receipts.mark_failure_notification(record.task_id, sent=bool(sent))
        if not sent:
            logger.warning(f"{log_prefix('Task', record.task_id)} 平台未确认失败通知")

    async def send_batches(
        self,
        record: GenerationTask,
        image_paths: list[str],
        *,
        info_message: str = "",
    ) -> DeliveryOutcome:
        """Send selected artifacts in configured batches and report per-path receipts."""
        outcome = DeliveryOutcome()
        pending_paths = list(dict.fromkeys(image_paths))
        max_per_message = max(1, self.config_manager.generation.max_images_per_message)
        total = len(pending_paths)
        for start in range(0, total, max_per_message):
            requested_batch = pending_paths[start : start + max_per_message]
            batch_paths = self.receipts.claim_delivery(record, requested_batch)
            claimed_set = set(batch_paths)
            for path in requested_batch:
                if path in claimed_set:
                    continue
                if path in record.delivered_paths:
                    outcome.already_sent_paths.append(path)
                elif path in record.runtime.in_flight:
                    outcome.in_flight_paths.append(path)
                elif path in record.sending_paths:
                    outcome.unknown_paths.append(path)
                else:
                    outcome.failed_paths.append(path)
            if not batch_paths:
                continue

            batch_index = start // max_per_message + 1
            try:
                chain = MessageChain()
                for file_path in batch_paths:
                    chain.file_image(file_path)
                if start + max_per_message >= total and info_message:
                    chain.message("\n" + info_message)
                sent = await self.context.send_message(record.unified_msg_origin, chain)
                self.receipts.confirm_delivery(record, batch_paths, sent=bool(sent))
                if sent:
                    outcome.sent_batches += 1
                    outcome.sent_paths.extend(batch_paths)
                else:
                    outcome.unknown_paths.extend(batch_paths)
                    error_message = f"第 {batch_index} 批发送失败: 平台未确认发送"
                    outcome.errors.append(error_message)
                    logger.warning(f"{LOG} {error_message}")
            except Exception as exc:
                self.receipts.mark_delivery_unknown(record, batch_paths)
                outcome.unknown_paths.extend(batch_paths)
                error_message = (
                    f"第 {batch_index} 批发送失败: {safe_log_error_body(exc, 160)}"
                )
                outcome.errors.append(error_message)
                logger.exception(f"{LOG} {error_message}")
            finally:
                # Persisted unresolved claims stay blocked for automatic retries.
                record.runtime.in_flight.difference_update(batch_paths)
        return outcome
