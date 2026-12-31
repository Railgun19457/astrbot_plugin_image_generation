"""Validate and reschedule interrupted tasks on plugin reload."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..config.manager import ConfigManager
    from ..generation.completion import GenerationCompletion
    from ..generation.executor import GenerationExecutor
    from ..generation.staging import ReferenceStaging
    from ..routing.session import SessionRouter
    from ..tasks.manager import TaskManager


from astrbot.api import logger

from ..routing.catalog import (
    incompatible,
)
from ..shared.logging import (
    log_prefix,
)
from ..shared.types import AdapterType
from ..tasks.models import (
    GenerationTask,
    GenerationTaskCreationError,
)

LOG = log_prefix("Submission")


@dataclass
class GenerationRecovery:
    config_manager: ConfigManager
    router: SessionRouter
    staging: ReferenceStaging
    task_manager: TaskManager
    generation_executor: GenerationExecutor
    completion: GenerationCompletion

    def resume(
        self,
        resumable_records: list[GenerationTask],
    ) -> None:
        """Re-enqueue persisted unfinished tasks after plugin reload."""
        if not resumable_records:
            return
        global_model, _ = self.router.resolve_session_model()
        resumed_count = 0
        for record in resumable_records:
            # Recovery can fail before the task is re-enqueued.
            self.task_manager.add_generation_task_terminal_callback(
                record.task_id, self.completion.on_terminal
            )
            model = record.model.strip()
            try:
                if model and model == global_model:
                    generator, resolved_model = self.router.prepare_generation_model()
                else:
                    generator, resolved_model = self.router.prepare_generation_model(
                        record.unified_msg_origin or None, requested_model=model
                    )
                if generator.adapter_config.type == AdapterType.NOVELAI:
                    # A recovered synchronous paid request cannot prove that an
                    # upstream image was not already billed before interruption.
                    raise GenerationTaskCreationError(
                        "rejected", "NovelAI 重载任务需人工确认，未重新付费提交"
                    )
                if record.remote_status():
                    from ..adapters.providers.custom_http_adapter import (
                        CustomHTTPAdapter,
                    )

                    job = record.remote_jobs.get("1", {})
                    if (
                        record.requested_count != 1
                        or record.pending_paths
                        or record.delivered
                        or not job.get("id")
                        or not isinstance(generator.adapter, CustomHTTPAdapter)
                        or job.get("signature") != generator.adapter.signature()
                        or job.get("stage") not in {"submitted", "pending", "running"}
                    ):
                        raise GenerationTaskCreationError(
                            "rejected", "远端提交或交付状态待人工核对，未重新生成"
                        )
                if model and resolved_model != model:
                    raise GenerationTaskCreationError(
                        "model_not_found", f"原生图模型不可用: {model}"
                    )
            except GenerationTaskCreationError as exc:
                self.task_manager.mark_generation_task_failed(
                    record.task_id,
                    f"插件重载后无法恢复任务: {exc.message}",
                )
                continue
            record.model = resolved_model
            staged_images = self.staging.load(record.reference_image_paths)
            if (
                len(staged_images) != record.reference_image_count
                or record.sending_paths
                or record.delivered_paths
            ):
                self.task_manager.mark_generation_task_failed(
                    record.task_id, "重载时参考图不完整或已开始投递，已停止自动恢复"
                )
                continue
            profile = self.config_manager.catalog.get(resolved_model)
            if profile:
                mismatch = incompatible(
                    profile,
                    len(staged_images),
                    record.gif_requested,
                    record.aspect_ratio,
                    record.resolution,
                    edit=record.strict_edit,
                    pixels=record.requested_pixels,
                )
                if mismatch and not record.remote_status():
                    self.task_manager.mark_generation_task_failed(
                        record.task_id, "重载后模型不再兼容: " + mismatch
                    )
                    continue
            if self.task_manager.enqueue_resumed_generation_task(
                record.task_id,
                self.generation_executor.bind(record, generator, staged_images),
            ):
                resumed_count += 1
        if resumed_count:
            logger.info(f"{LOG} 已恢复插件重载前未完成的生图任务: {resumed_count} 个")
