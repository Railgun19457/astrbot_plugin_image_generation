"""Validated generation intents and submission to the task queue."""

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
    from ..tasks.usage import UsageManager


from functools import partial
from typing import Any

from astrbot.api.event import AstrMessageEvent

from ..references.collector import (
    ensure_image_data,
)
from ..routing.catalog import (
    incompatible,
    select_size,
)
from ..routing.policy import scope_for
from ..shared.logging import safe_log_text
from ..shared.types import ImageCapability, ImageData
from ..tasks.models import (
    GenerationTask,
    GenerationTaskCreationError,
    GenerationTaskItem,
)
from ..templates.prompts import format_template_summary


@dataclass(frozen=True, kw_only=True)
class GenerationRequest:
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


@dataclass
class GenerationSubmission:
    config_manager: ConfigManager
    router: SessionRouter
    staging: ReferenceStaging
    task_manager: TaskManager
    generation_executor: GenerationExecutor
    usage_manager: UsageManager
    completion: GenerationCompletion

    def submit(self, intent: GenerationRequest) -> GenerationTask:
        task_id = intent.task_id
        unified_msg_origin = intent.unified_msg_origin
        image_count = intent.image_count
        preset = intent.preset
        preset_label = intent.preset_label
        source_event = intent.source_event
        sender_id = intent.sender_id
        group_id = intent.group_id
        caller_type = intent.caller_type
        route_scope = scope_for(
            self.config_manager,
            intent.selection_source
            or ("explicit" if intent.requested_model else "default"),
            intent.pixels,
            intent.requested_model,
        )
        if preset is None:
            preset, preset_label = format_template_summary(
                intent.presets or [],
                intent.personas or [],
            )
        image_count = self.config_manager.normalize_image_count(image_count)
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
        if str(intent.requested_model or "").strip():
            resolved_generator, current_model = self.router.prepare_generation_model(
                unified_msg_origin or None,
                requested_model=intent.requested_model,
                requirements=dict(
                    count=len(intent.images_data or []),
                    gif=intent.gif_requested,
                    ratio=intent.aspect_ratio,
                    resolution=intent.resolution,
                    edit=intent.strict_edit,
                    pixels=intent.pixels,
                )
                if route_scope == "same_model"
                else None,
            )
        else:
            resolved_generator, current_model = self.router.get_generator_for_session(
                unified_msg_origin or None, explicit_model=intent.model
            )
        if (
            route_scope != "same_model"
            and intent.model
            and current_model != intent.model
        ):
            raise GenerationTaskCreationError(
                "model_not_found", "模型配置已变化，请重试"
            )
        if intent.images_data and not (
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
                intent.requested_model
                and not profile["selectable"]
                and not intent.is_usage_limit_admin
            ):
                raise GenerationTaskCreationError(
                    "rejected", "模型已停用或不允许主动选择"
                )
            cfg = resolved_generator.adapter_config
            if (
                intent.requested_model
                or intent.pixels
                or intent.strict_edit
                or any(
                    m.get("id") == cfg.model and m.get("capabilities")
                    for m in cfg.extra.get("model_cache", [])
                )
                or cfg.extra.get("model_profiles", {}).get(cfg.model)
            ):
                reason = incompatible(
                    profile,
                    len(intent.images_data or []),
                    intent.gif_requested,
                    intent.aspect_ratio,
                    intent.resolution,
                    edit=intent.strict_edit,
                    pixels=intent.pixels,
                )
                if reason:
                    raise GenerationTaskCreationError("rejected", reason)
                native_size = select_size(
                    profile, intent.aspect_ratio, intent.resolution, intent.pixels
                )
        images = [ensure_image_data(item) for item in intent.images_data or []]
        quota_date, quota_scopes, quota_exempt = self.usage_manager.reserve_task(
            task_id,
            unified_msg_origin,
            image_count,
            sender_id=sender_id,
            message_type=message_type,
            group_id=str(group_id or "").strip(),
            is_admin=intent.is_usage_limit_admin,
        )

        try:
            staged_ref_paths = self.staging.stage(task_id, images)
            record = GenerationTask(
                prompt_summary=safe_log_text(intent.prompt, 80),
                items={
                    i: GenerationTaskItem(index=i) for i in range(1, image_count + 1)
                },
                task_id=task_id,
                source=intent.source,
                unified_msg_origin=unified_msg_origin,
                conversation_id=conversation_id,
                prompt=intent.prompt,
                reference_image_count=len(intent.images_data or []),
                requested_count=image_count,
                aspect_ratio=intent.aspect_ratio,
                resolution=intent.resolution,
                model=current_model,
                native_size=native_size,
                model_locked=route_scope == "pinned",
                route_scope=route_scope,
                auto_candidates=intent.auto_candidates,
                requested_pixels=intent.pixels,
                strict_edit=intent.strict_edit,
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
                is_usage_limit_admin=intent.is_usage_limit_admin,
                auto_send=intent.auto_send,
                gif_requested=intent.gif_requested,
                reference_image_paths=staged_ref_paths,
                wakeup_meta=wakeup_meta,
            )
            self.task_manager.enqueue(
                record,
                partial(
                    self.generation_executor.execute, record, resolved_generator, images
                ),
                terminal_callback=self.completion.on_terminal,
            )
        except BaseException:
            self.usage_manager.rollback_task(task_id)
            self.staging.cleanup(task_id)
            raise
        # Start the cooldown window only after the task is actually accepted.
        self.usage_manager.record_request_timestamp(
            unified_msg_origin,
            is_admin=intent.is_usage_limit_admin,
        )
        return record
