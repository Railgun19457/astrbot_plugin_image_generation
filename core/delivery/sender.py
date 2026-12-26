"""One sender for commands, automatic completion, agent delivery and manual resend."""

from astrbot.api import logger
from astrbot.api.event import MessageChain

from ..shared.logging import log_prefix, safe_log_error_body
from ..tasks.models import GenerationTaskRecord

LOG = log_prefix("Delivery")


class DeliveryMixin:
    async def send_artifacts(
        self, record: GenerationTaskRecord, *, resend: bool = False
    ):
        paths = [a.path for a in record.artifacts if resend or a.delivery == "pending"]
        return await self._send_generated_images(record, paths, resend=resend)

    async def _send_generated_images(
        self,
        record: GenerationTaskRecord,
        image_paths: list[str],
        *,
        resend: bool = False,
        info_message: str = "",
    ) -> tuple[int, list[str]]:
        """Send generated images in configured batches."""
        max_per_message = max(1, self.config_manager.max_images_per_message)
        total = len(image_paths)
        sent_batches = 0
        errors: list[str] = []
        for start in range(0, total, max_per_message):
            batch_paths = self.task_manager.claim_delivery(
                record, image_paths[start : start + max_per_message], resend=resend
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
                self.task_manager.confirm_delivery(record, batch_paths, sent=bool(sent))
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
