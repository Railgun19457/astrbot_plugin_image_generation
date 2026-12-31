"""Validated generation intents and submission to the task queue."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ..audit.safety import SafetyAuditor
from ..routing.parameters import resolve_parameters
from ..routing.policy import route_id, select_auto
from .options import is_explicit_size
from .preparation import check_admission, prepare_prompt

if TYPE_CHECKING:
    from ..config.manager import ConfigManager
    from ..generation.completion import GenerationCompletion
    from ..generation.executor import GenerationExecutor
    from ..generation.staging import ReferenceStaging
    from ..routing.session import SessionRouter
    from ..tasks.manager import TaskManager
    from ..tasks.usage import UsageManager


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
    images_data: list[ImageData | tuple[bytes, str]] | None = None
    quoted_text: str = ""
    unified_msg_origin: str
    aspect_ratio: str
    resolution: str
    image_count: int | None
    is_usage_limit_admin: bool
    preset: str | None = None
    preset_label: str = "预设"
    presets: str | list[str] | None = None
    personas: str | list[str] | None = None
    source_event: AstrMessageEvent | None = None
    sender_id: str | None = None
    group_id: str | None = None
    caller_type: str = "auto"
    agent_delivery: bool = False
    auto_send: bool = True
    allow_send: bool = True
    delivery_mode: str = ""
    user_prompt: str = ""
    negative_prompt: str | None = None
    parameters: dict = field(default_factory=dict)
    gif_requested: bool = False
    model: str | None = None
    pixels: str = ""
    strict_edit: bool = False
    requested_model: str | None = None
    selection_source: str = ""
    route_id: str = ""
    route_path: tuple[str, ...] = ()


@dataclass
class GenerationService:
    safety_auditor: SafetyAuditor
    config_manager: ConfigManager
    router: SessionRouter
    staging: ReferenceStaging
    task_manager: TaskManager
    generation_executor: GenerationExecutor
    usage_manager: UsageManager
    completion: GenerationCompletion

    async def submit(self, request: GenerationRequest, collect) -> GenerationTask:
        """Check the caller and prompt before invoking the entry-specific collector."""
        cfg = self.config_manager
        scope = request.unified_msg_origin
        event = request.source_event
        sender = str(
            (event.get_sender_id() if event else request.sender_id) or ""
        ).strip()
        caller = "user" if event else request.caller_type
        if caller == "auto":
            caller = "user" if sender or scope else "system"
        if (
            caller not in {"user", "system"}
            or (caller == "user" and (not sender or not scope))
            or (caller == "system" and sender)
            or (event and event.unified_msg_origin != scope)
        ):
            raise GenerationTaskCreationError(
                "invalid_identity",
                "用户调用需要真实发送者和会话，系统调用不能携带发送者",
            )
        count = cfg.normalize_image_count(request.image_count)
        prompt, ratio, resolution, presets, personas, refs, error = prepare_prompt(
            cfg,
            prompt=request.prompt,
            presets=request.presets,
            personas=request.personas,
            aspect_ratio=cfg.generation.default_aspect_ratio,
            resolution=cfg.generation.default_resolution,
            fixed_aspect_ratio=request.aspect_ratio
            if is_explicit_size(request.aspect_ratio)
            else None,
            fixed_resolution=request.resolution
            if is_explicit_size(request.resolution)
            else None,
        )
        if error:
            raise GenerationTaskCreationError("template_not_found", error)
        negative = None
        values = {}
        for names, templates in ((presets, cfg.presets), (personas, cfg.personas)):
            for name in names:
                template = templates[name]
                if template.negative_prompt is not None:
                    negative = template.negative_prompt
                values.update(template.parameters)
        if request.negative_prompt is not None:
            negative = request.negative_prompt
        if not isinstance(request.parameters, dict) or (
            negative is not None and not isinstance(negative, str)
        ):
            raise GenerationTaskCreationError(
                "rejected", "负面提示词或高级参数类型错误"
            )
        values.update(request.parameters)
        request = replace(request, negative_prompt=negative, parameters=values)
        if request.quoted_text:
            prompt = f"{request.quoted_text}\n{prompt}".strip()
        if not prompt:
            raise GenerationTaskCreationError(
                "empty_prompt", "请提供图片生成提示词、预设或人设"
            )
        if request.pixels:
            from ..commands.parser import normalize_size

            try:
                request = replace(request, pixels=normalize_size(str(request.pixels)))
            except ValueError as exc:
                raise GenerationTaskCreationError("rejected", str(exc)) from exc
            ratio = resolution = ""
        choice, source = self.router.select_binding(
            scope, request.requested_model, cfg.template_model(presets, personas)
        )
        auto = route_id(cfg, choice or "")
        generator = None
        if not auto:
            try:
                generator, key = self.router.prepare_generation_model(
                    scope, requested_model=choice
                )
            except GenerationTaskCreationError as exc:
                if source in ("template", "session") or (
                    source == "default" and choice
                ):
                    raise GenerationTaskCreationError(
                        exc.code,
                        {"session": "会话", "template": "模板", "default": "全局"}[
                            source
                        ]
                        + "绑定模型不可用："
                        + exc.message,
                    ) from exc
                raise
        await check_admission(
            self,
            scope,
            prompt + ("\n负面提示词：" + negative if negative else ""),
            count,
            is_admin=request.is_usage_limit_admin,
            event=event,
            sender_id=sender,
            group_id=request.group_id,
        )
        images = await collect(
            refs, generator if not choice or choice in cfg.catalog else None
        )
        path = ()
        if auto:
            key, path = select_auto(
                cfg,
                auto,
                {
                    "prompt": request.prompt or "",
                    "merged": prompt,
                    "references": len(images),
                    "count": count,
                    "gif": request.gif_requested,
                    "ratio": ratio,
                    "requested_ratio": request.aspect_ratio,
                    "resolution": resolution,
                    "requested_resolution": request.resolution,
                    "edit": request.strict_edit,
                    "pixels": request.pixels,
                    "negative_prompt": negative,
                    "parameters": values,
                    "llm": request.source == "LLM工具",
                    "presets": presets,
                    "personas": personas,
                    "source": {"指令": "指令", "LLM工具": "LLM", "Page": "WebUI"}.get(
                        request.source, "API"
                    ),
                    "session": scope,
                    "user": sender,
                    "session_type": "群聊"
                    if (event.get_group_id() if event else request.group_id)
                    else "私聊",
                },
            )
            choice = key
            source = "auto"
        elif source in ("default", "session") and choice and choice not in cfg.catalog:
            _, key = self.router.prepare_generation_model(
                scope,
                requested_model=choice,
                requirements={
                    "count": len(images),
                    "gif": request.gif_requested,
                    "ratio": ratio,
                    "resolution": resolution,
                    "edit": request.strict_edit,
                    "pixels": request.pixels,
                    "negative_prompt": negative,
                    "parameters": values,
                    "llm": request.source == "LLM工具",
                },
            )
            choice = key
        raw_user_prompt = str(request.user_prompt or request.prompt or "").strip()
        prepared = replace(
            request,
            prompt=prompt,
            user_prompt=raw_user_prompt,
            presets=presets,
            personas=personas,
            aspect_ratio=ratio,
            resolution=resolution,
            images_data=images,
            image_count=count,
            model=key,
            requested_model=choice,
            selection_source=source,
            route_id=auto,
            route_path=path,
            sender_id=sender,
            caller_type=caller,
        )
        return self._enqueue(prepared)

    def _enqueue(self, intent: GenerationRequest) -> GenerationTask:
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
        message_type = None
        conversation_id = ""
        effective_delivery_mode = str(intent.delivery_mode or "").strip()
        if not effective_delivery_mode:
            if intent.agent_delivery:
                effective_delivery_mode = "agent"
            elif intent.auto_send:
                effective_delivery_mode = "direct"
            else:
                effective_delivery_mode = "none"
        wakeup_meta: dict[str, Any] = {
            "agent_delivery": intent.agent_delivery,
            "delivery_mode": effective_delivery_mode,
            "allow_send": bool(intent.allow_send),
        }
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
        sender_id = str(sender_id or "").strip()
        if str(intent.requested_model or "").strip():
            resolved_generator, current_model = self.router.prepare_generation_model(
                unified_msg_origin or None,
                requested_model=intent.requested_model,
                requirements={
                    "count": len(intent.images_data or []),
                    "gif": intent.gif_requested,
                    "ratio": intent.aspect_ratio,
                    "resolution": intent.resolution,
                    "edit": intent.strict_edit,
                    "pixels": intent.pixels,
                    "negative_prompt": intent.negative_prompt,
                    "parameters": intent.parameters,
                    "llm": intent.source == "LLM工具",
                }
                if route_scope == "same_model"
                else None,
            )
        else:
            resolved_generator, current_model = self.router.prepare_generation_model(
                unified_msg_origin or None, requested_model=intent.model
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
        effective_negative, effective_parameters = (
            intent.negative_prompt,
            intent.parameters,
        )
        if profile:
            if not profile["enabled"]:
                raise GenerationTaskCreationError("rejected", "模型已停用")
            reason = incompatible(
                profile,
                len(intent.images_data or []),
                intent.gif_requested,
                intent.aspect_ratio,
                intent.resolution,
                edit=intent.strict_edit,
                pixels=intent.pixels,
                negative_prompt=intent.negative_prompt,
                parameters=intent.parameters,
                llm=intent.source == "LLM工具",
            )
            if reason:
                raise GenerationTaskCreationError("rejected", reason)
            native_size = select_size(
                profile, intent.aspect_ratio, intent.resolution, intent.pixels
            )
            effective_negative, effective_parameters = resolve_parameters(
                profile,
                intent.negative_prompt,
                intent.parameters,
                llm=intent.source == "LLM工具",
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
                user_prompt=intent.user_prompt,
                reference_image_count=len(intent.images_data or []),
                requested_count=image_count,
                aspect_ratio=intent.aspect_ratio,
                resolution=intent.resolution,
                model=current_model,
                provider_id=profile["provider_id"] if profile else "",
                native_size=native_size,
                model_locked=route_scope == "pinned",
                route_scope=route_scope,
                route_id=intent.route_id,
                route_path=intent.route_path,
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
                negative_prompt=intent.negative_prompt,
                parameters=intent.parameters,
                effective_negative_prompt=effective_negative,
                effective_parameters=effective_parameters,
                gif_requested=intent.gif_requested,
                reference_image_paths=staged_ref_paths,
                wakeup_meta=wakeup_meta,
            )
            self.task_manager.enqueue(
                record,
                self.generation_executor.bind(record, resolved_generator, images),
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
