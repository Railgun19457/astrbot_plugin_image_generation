"""One sender for commands, automatic completion and agent delivery."""

from astrbot.api import logger
from astrbot.api.event import MessageChain

from ..formatting.result import format_generation_failure_message
from ..shared.logging import log_prefix, safe_log_error_body
from ..tasks.models import GenerationTask, GenerationTaskStatus

LOG = log_prefix("Delivery")


from dataclasses import dataclass

from astrbot.api.star import Context

from ..config.manager import ConfigManager
from ..tasks.receipts import DeliveryReceipts


@dataclass
class ResultSender:
    context: Context
    config_manager: ConfigManager
    receipts: DeliveryReceipts

    async def notify_failure(self, record: GenerationTask) -> None:
        """Notify once even when the background agent produces no reply."""
        if (
            record.status != GenerationTaskStatus.FAILED
            or record.delivered
            or record.runtime.failure_notice_started
            or not record.unified_msg_origin
            or not (
                record.auto_send
                or (
                    record.source == "LLM工具"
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
        sent = await self.context.send_message(
            record.unified_msg_origin, MessageChain().message(message)
        )
        if sent:
            self.receipts.mark_generation_task_delivered(record.task_id, paths=[])
        else:
            logger.warning(f"{log_prefix('Task', record.task_id)} 平台未确认失败通知")

    async def send_artifacts(self, record: GenerationTask):
        paths = [a.path for a in record.artifacts if a.delivery == "pending"]
        return await self.send_batches(record, paths)

    async def send_batches(
        self,
        record: GenerationTask,
        image_paths: list[str],
        *,
        info_message: str = "",
    ) -> tuple[int, list[str]]:
        """Send generated images in configured batches."""
        max_per_message = max(1, self.config_manager.generation.max_images_per_message)
        total = len(image_paths)
        sent_batches = 0
        errors: list[str] = []
        for start in range(0, total, max_per_message):
            batch_paths = self.receipts.claim_delivery(
                record, image_paths[start : start + max_per_message]
            )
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
                if not sent:
                    raise RuntimeError("平台未确认发送")
                sent_batches += 1
            except Exception as exc:
                error_message = (
                    f"第 {batch_index} 批发送失败: {safe_log_error_body(exc, 160)}"
                )
                errors.append(error_message)
                logger.exception(f"{LOG} {error_message}")
            finally:
                # Persisted unresolved claims stay blocked for automatic retries.
                record.runtime.in_flight.difference_update(batch_paths)
        return sent_batches, errors
