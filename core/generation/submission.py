"""AstrBot image generation plugin entrypoint."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from ..adapters.generator import ImageGenerator
from ..generation.executor import GenerationExecutor
from ..generation.image_processor import (
    GENERATED_IMAGE_EXTENSIONS,
    ensure_image_dir,
)
from ..references.collector import (
    ensure_image_data,
)
from ..routing.catalog import (
    incompatible,
    select_size,
)
from ..routing.policy import scope_for
from ..shared.logging import (
    log_prefix,
    safe_log_text,
)
from ..shared.types import ImageCapability, ImageData
from ..tasks.models import (
    GenerationTaskCreationError,
    GenerationTaskRecord,
    GenerationTaskStatus,
)
from ..templates.prompts import format_template_summary

LOG = log_prefix("Submission")


@dataclass(frozen=True, kw_only=True)
class GenerationIntent:
    """Normalized input shared by chat, tools, dashboard and public service."""

    task_id: str
    source: str
    prompt: str
    images_data: list[ImageData | tuple[bytes, str]] | None
    unified_msg_origin: str
    aspect_ratio: str
    resolution: str
    image_count: int
    is_usage_limit_admin: bool
    preset: str | None = None
    preset_label: str = "预设"
    presets: list[str] | None = None
    personas: list[str] | None = None
    source_event: AstrMessageEvent | None = None
    sender_id: str | None = None
    group_id: str | None = None
    caller_type: str = "auto"
    agent_delivery: bool = False
    auto_send: bool = True
    gif_requested: bool = False
    model: str | None = None
    pixels: str = ""
    strict_edit: bool = False
    requested_model: str | None = None
    selection_source: str = ""
    auto_candidates: tuple[str, ...] = ()


@dataclass(frozen=True)
class GenerationPlan:
    """Validated execution inputs. Same factory for fresh and resumed work."""

    record: GenerationTaskRecord
    generator: ImageGenerator
    images: tuple[ImageData, ...]

    def execute(self, executor: GenerationExecutor):
        rec = self.record
        return executor.generate_and_send_image_async(
            prompt=rec.prompt,
            images_data=list(self.images) or None,
            unified_msg_origin=rec.unified_msg_origin,
            aspect_ratio=rec.aspect_ratio,
            resolution=rec.resolution,
            image_count=rec.requested_count,
            task_id=rec.task_id,
            is_usage_limit_admin=rec.is_usage_limit_admin,
            auto_send=rec.auto_send,
            gif_requested=rec.gif_requested,
            generator=self.generator,
            existing_result_paths=list(rec.pending_paths),
            existing_result_count=rec.result_count,
        )


class GenerationSubmissionMixin:
    def _stage_task_reference_images(
        self,
        task_id: str,
        images_data: list[ImageData | tuple[bytes, str]] | None,
    ) -> list[str]:
        """Persist task reference images so a reload can resume image-to-image tasks."""
        if not images_data or not self.config_manager.resume_tasks_on_reload:
            return []
        target_dir = ensure_image_dir(self.pending_task_refs_dir / task_id)
        staged_paths: list[str] = []
        for idx, raw_image in enumerate(images_data):
            image = ensure_image_data(raw_image)
            suffix = GENERATED_IMAGE_EXTENSIONS.get(image.mime_type, ".png")
            file_path = target_dir / f"ref_{idx}{suffix}"
            try:
                file_path.write_bytes(image.data)
                staged_paths.append(str(file_path))
            except OSError as exc:
                logger.warning(
                    f"{log_prefix('Task', task_id)} 暂存参考图失败: {safe_log_text(exc, 160)}"
                )
                raise
        return staged_paths

    def _load_staged_reference_images(self, paths: list[str]) -> list[ImageData]:
        """Load staged reference images back from disk for a resumed task."""
        images: list[ImageData] = []
        for raw_path in paths:
            file_path = Path(raw_path)
            if not file_path.is_file():
                continue
            try:
                data = file_path.read_bytes()
            except OSError:
                continue
            validated = self.image_processor.validate_image_data(
                data,
                log_source=file_path.name,
            )
            if validated:
                images.append(validated)
        return images

    def _cleanup_task_reference_files(self, task_id: str) -> None:
        """Remove staged reference images once a task reaches terminal state."""
        target_dir = self.pending_task_refs_dir / task_id
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)

    def _cleanup_orphan_reference_dirs(self) -> None:
        """Remove stale reference directories belonging to inactive tasks."""
        if not self.pending_task_refs_dir.is_dir():
            return
        active_ids = {
            record.task_id
            for record in self.task_manager.list_generation_tasks(
                include_finished=False,
                limit=500,
            )
        }
        for child in self.pending_task_refs_dir.iterdir():
            if child.is_dir() and child.name not in active_ids:
                shutil.rmtree(child, ignore_errors=True)

    def _resume_persisted_tasks(
        self,
        resumable_records: list[GenerationTaskRecord],
    ) -> None:
        """Re-enqueue persisted unfinished tasks after plugin reload."""
        if not resumable_records:
            return
        global_model, _ = self.resolve_session_model()
        resumed_count = 0
        for record in resumable_records:
            # Recovery can fail before the task is re-enqueued.
            self.task_manager.add_generation_task_terminal_callback(
                record.task_id, self._handle_generation_task_terminal
            )
            model = record.model.strip()
            try:
                if model and model == global_model:
                    generator, resolved_model = self.prepare_generation_model()
                else:
                    generator, resolved_model = self.prepare_generation_model(
                        record.unified_msg_origin or None, requested_model=model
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
            staged_images = self._load_staged_reference_images(
                record.reference_image_paths
            )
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
            if record.wakeup_meta.get("agent_delivery"):
                # A reloaded plugin has no surviving framework tool waiter.
                record.auto_send = True
                record.wakeup_meta.pop("agent_delivery")
            plan = GenerationPlan(record, generator, tuple(staged_images))

            if self.task_manager.enqueue_resumed_generation_task(
                record.task_id,
                lambda plan=plan: plan.execute(self.generation_executor),
            ):
                resumed_count += 1
        if resumed_count:
            logger.info(f"{LOG} 已恢复插件重载前未完成的生图任务: {resumed_count} 个")

    def create_generation_task(self, **kwargs) -> GenerationTaskRecord:
        return self.submit_intent(GenerationIntent(**kwargs))

    def submit_intent(self, intent: GenerationIntent) -> GenerationTaskRecord:
        task_id = intent.task_id
        source = intent.source
        prompt = intent.prompt
        images_data = intent.images_data
        unified_msg_origin = intent.unified_msg_origin
        aspect_ratio = intent.aspect_ratio
        resolution = intent.resolution
        image_count = intent.image_count
        is_usage_limit_admin = intent.is_usage_limit_admin
        preset = intent.preset
        preset_label = intent.preset_label
        presets = intent.presets
        personas = intent.personas
        source_event = intent.source_event
        sender_id = intent.sender_id
        group_id = intent.group_id
        caller_type = intent.caller_type
        auto_send = intent.auto_send
        gif_requested = intent.gif_requested
        model = intent.model
        pixels = intent.pixels
        strict_edit = intent.strict_edit
        requested_model = intent.requested_model
        route_scope = scope_for(
            self.config_manager,
            intent.selection_source or ("explicit" if requested_model else "default"),
            pixels,
        )
        if preset is None:
            preset, preset_label = format_template_summary(
                presets or [],
                personas or [],
            )
        image_count = self.normalize_image_count(image_count)
        message_type = None
        conversation_id = ""
        wakeup_meta: dict[str, Any] = {"agent_delivery": intent.agent_delivery}
        if source_event is not None:
            if source_event.unified_msg_origin != unified_msg_origin:
                raise GenerationTaskCreationError(
                    "invalid_identity", "发送者事件与任务会话不一致"
                )
            sender_id = source_event.get_sender_id()
            message_type = source_event.get_message_type()
            group_id = source_event.get_group_id()
            source_request = source_event.get_extra("provider_request")
            conversation_id = str(
                getattr(
                    getattr(source_event, "agent_session", None), "session_id", None
                )
                or getattr(getattr(source_request, "conversation", None), "cid", None)
                or ""
            ).strip()
            caller_type = (
                "user"
                if sender_id
                or self.config_manager.usage_settings.enable_user_daily_limit
                else "legacy"
            )
        sender_id = str(sender_id or "").strip()
        if caller_type == "auto":
            caller_type = (
                "user" if sender_id else ("legacy" if unified_msg_origin else "system")
            )
        if caller_type not in {"user", "system", "legacy"}:
            raise GenerationTaskCreationError("invalid_identity", "无效的调用身份类型")
        if sender_id and not unified_msg_origin:
            raise GenerationTaskCreationError(
                "invalid_identity", "个人额度需要真实发送者及会话 UMO"
            )
        if caller_type == "system" and sender_id:
            raise GenerationTaskCreationError(
                "invalid_identity", "系统调用不能携带用户身份"
            )
        if caller_type == "user" and not sender_id:
            raise GenerationTaskCreationError(
                "invalid_identity", "用户调用缺少真实发送者 ID"
            )
        if sender_id:
            caller_type = "user"
        if str(requested_model or "").strip():
            resolved_generator, current_model = self.prepare_generation_model(
                unified_msg_origin or None, requested_model=requested_model
            )
        else:
            resolved_generator, current_model = self.get_generator_for_session(
                unified_msg_origin or None, explicit_model=model
            )
        if model and current_model != model:
            raise GenerationTaskCreationError(
                "model_not_found", "模型配置已变化，请重试"
            )
        if images_data and not (
            resolved_generator.adapter.get_capabilities()
            & ImageCapability.IMAGE_TO_IMAGE
        ):
            raise GenerationTaskCreationError(
                "invalid_reference_image", "当前模型不支持参考图"
            )
        profile = self.config_manager.catalog.get(current_model)
        native_size = ""
        if profile:
            if not profile["enabled"] or (
                requested_model
                and not profile["selectable"]
                and not is_usage_limit_admin
            ):
                raise GenerationTaskCreationError(
                    "rejected", "模型已停用或不允许主动选择"
                )
            cfg = resolved_generator.adapter_config
            if (
                requested_model
                or pixels
                or strict_edit
                or any(
                    m.get("id") == cfg.model and m.get("capabilities")
                    for m in cfg.extra.get("model_cache", [])
                )
                or cfg.extra.get("model_profiles", {}).get(cfg.model)
            ):
                reason = incompatible(
                    profile,
                    len(images_data or []),
                    gif_requested,
                    aspect_ratio,
                    resolution,
                    edit=strict_edit,
                    pixels=pixels,
                )
                if reason:
                    raise GenerationTaskCreationError("rejected", reason)
                native_size = select_size(profile, aspect_ratio, resolution, pixels)
        images = tuple(ensure_image_data(item) for item in images_data or [])
        quota_date, quota_scopes, quota_exempt = self.usage_manager.reserve_task(
            task_id,
            unified_msg_origin,
            image_count,
            sender_id=sender_id,
            message_type=message_type,
            group_id=str(group_id or "").strip(),
            is_admin=is_usage_limit_admin,
        )

        def _generation_coro_factory():
            return GenerationPlan(record, resolved_generator, images).execute(
                self.generation_executor
            )

        try:
            staged_ref_paths = self._stage_task_reference_images(task_id, images_data)
            record = self.task_manager.create_generation_task(
                _generation_coro_factory,
                task_id=task_id,
                source=source,
                unified_msg_origin=unified_msg_origin,
                conversation_id=conversation_id,
                prompt=prompt,
                reference_image_count=len(images_data or []),
                requested_count=image_count,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                model=current_model,
                native_size=native_size,
                model_locked=route_scope == "pinned",
                route_scope=route_scope,
                auto_candidates=intent.auto_candidates,
                requested_pixels=pixels,
                strict_edit=strict_edit,
                preset=preset,
                preset_label=preset_label,
                usage_scope=unified_msg_origin,
                quota_version=3,
                sender_id=sender_id,
                quota_caller_type=caller_type,
                quota_scopes=quota_scopes,
                quota_exempt=quota_exempt,
                reserved_count=image_count if quota_scopes and not quota_exempt else 0,
                quota_date=quota_date,
                is_usage_limit_admin=is_usage_limit_admin,
                auto_send=auto_send,
                gif_requested=gif_requested,
                reference_image_paths=staged_ref_paths,
                wakeup_meta=wakeup_meta,
                terminal_callback=self._handle_generation_task_terminal,
            )
        except BaseException:
            self.usage_manager.rollback_task(task_id)
            self._cleanup_task_reference_files(task_id)
            raise
        # Start the cooldown window only after the task is actually accepted.
        self.usage_manager.record_request_timestamp(
            unified_msg_origin,
            is_admin=is_usage_limit_admin,
        )
        return record

    def _handle_generation_task_terminal(self, record: GenerationTaskRecord):
        """Handle quota and staged file cleanup when a task reaches terminal state.

        Args:
            record: Terminal generation task record.
        """
        self._cleanup_task_reference_files(record.task_id)
        self.generation_executor.settle_generation_task_quota_once(record.task_id)
        if self.retired_generators_idle():
            self.task_manager.create_task(
                self.generator_pool.close_retired(),
                name="image_generation_release_retired",
            )
        # The queue awaits failure notification before waking tool waiters.
        if record.status == GenerationTaskStatus.FAILED:
            return self.generation_executor.notify_failure(record)
        return None
