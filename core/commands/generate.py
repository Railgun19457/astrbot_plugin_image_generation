"""Generate command handlers."""

from __future__ import annotations

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from ..commands.parser import parse_command
from ..generation.options import (
    is_explicit_size,
)
from ..generation.quoted_text import collect_quoted_text, has_quoted_text_source
from ..references.collector import (
    collect_command_reference_images,
)
from ..routing.catalog import (
    AUTO,
    rank_models,
)
from ..shared.logging import (
    log_prefix,
    mask_sensitive,
    safe_log_error_body,
    safe_log_text,
)
from ..shared.types import ImageCapability, ImageData
from ..tasks.ids import new_task_id
from ..tasks.models import (
    GenerationTaskCreationError,
)
from ..templates.prompts import format_template_summary

LOG = log_prefix("Command")


async def generate_image_command(self, event: AstrMessageEvent):
    """Handle the image generation command."""
    # Command replies must not fall through to the default LLM request.
    event.stop_event()
    user_id = event.unified_msg_origin
    is_usage_limit_admin = self.is_usage_limit_admin(event)

    user_input = (event.message_str or "").strip()
    masked_uid = mask_sensitive(user_id)
    logger.debug(f"{LOG} 收到生图指令: 用户={masked_uid}，输入长度={len(user_input)}")

    try:
        parsed = parse_command(
            user_input, event.get_extra("image_generation_shortcut") or ""
        )
        choice = parsed.choice
        auto = choice.casefold() in AUTO
        if auto and not self.config_manager.auto_route:
            raise ValueError("自动选择模型未启用")
        if choice and not auto:
            session_generator, session_model_key = self.prepare_generation_model(
                user_id, requested_model=choice
            )
        else:
            session_generator, session_model_key = self.get_generator_for_session(
                user_id
            )
    except (ValueError, GenerationTaskCreationError) as exc:
        yield event.plain_result(f"❌ {getattr(exc, 'message', str(exc))}")
        return
    edit = parsed.edit
    options = parsed.options
    raw_prompt = options.prompt
    # 引用消息或转发卡片本身也能作为素材，此时允许不写文字直接生图。
    target = event.get_extra("image_generation_template")
    if (
        not target
        and not parsed.templates
        and not raw_prompt
        and not has_quoted_text_source(event)
    ):
        yield event.plain_result(
            self.format_image_command_help(current_model=session_model_key)
        )
        return

    if not auto and (not session_generator or not session_generator.adapter):
        logger.debug(f"{LOG} 生图指令失败: 生成器未初始化，用户={masked_uid}")
        yield event.plain_result("❌ 生图生成器未初始化")
        return

    gif_requested = options.gif_requested
    pixels = parsed.pixels
    image_count = self.normalize_image_count(parsed.count)
    try:
        (
            prompt,
            aspect_ratio,
            resolution,
            matched_presets,
            matched_personas,
            template_images,
        ) = self._parse_command_prompt_templates(
            raw_prompt,
            self.config_manager.default_aspect_ratio,
            self.config_manager.default_resolution,
            target=target,
            explicit=parsed.templates,
            literal=parsed.literal,
        )
    except ValueError as exc:
        yield event.plain_result(f"❌ {exc}")
        return
    if is_explicit_size(options.aspect_ratio):
        aspect_ratio = str(options.aspect_ratio)
    if is_explicit_size(options.resolution):
        resolution = str(options.resolution)
    preset_or_persona, preset_label = format_template_summary(
        matched_presets,
        matched_personas,
    )

    if not choice:
        choice = self.config_manager.template_model(matched_presets, matched_personas)
        if choice:
            try:
                session_generator, session_model_key = self.prepare_generation_model(
                    user_id, requested_model=choice
                )
            except GenerationTaskCreationError as exc:
                yield event.plain_result(f"❌ 模板绑定模型不可用：{exc.message}")
                return
    if not auto and not self._generator_has_required_api_key(session_generator):
        logger.debug(f"{LOG} 生图指令失败: 未配置 API Key，用户={masked_uid}")
        yield event.plain_result("❌ 未配置 API Key，无法生成图片")
        return

    # 引用消息与合并转发卡片的文字并入提示词；只解析一层。
    # 放在用户自己写的要求前面，作为素材。解析会调用平台接口，故放在前置校验之后。
    has_source = has_quoted_text_source(event)
    quoted_text = await collect_quoted_text(event) if has_source else ""
    if quoted_text:
        prompt = f"{quoted_text}\n{prompt}".strip() if prompt else quoted_text

    if not prompt:
        if has_source:
            yield event.plain_result(
                "❌ 未能从引用或转发的消息中读取到文字，请补充提示词！"
            )
        else:
            yield event.plain_result("❌ 请提供图片生成的提示词或预设名称！")
        return

    check_result = self.usage_manager.check_rate_limit(
        user_id,
        is_admin=is_usage_limit_admin,
        requested_count=image_count,
        sender_id=event.get_sender_id(),
        message_type=event.get_message_type(),
        group_id=event.get_group_id(),
    )
    if isinstance(check_result, str):
        if check_result:
            yield event.plain_result(check_result)
        return

    prompt_allowed, prompt_reason = await self.safety_auditor.audit_prompt(
        prompt, event.unified_msg_origin
    )
    if not prompt_allowed:
        logger.warning(
            f"{LOG} 提示词审核未通过: 用户={masked_uid}, 原因={safe_log_text(prompt_reason, 160)}"
        )
        yield event.plain_result(f"❌ 提示词审核未通过: {prompt_reason}")
        return

    if rejection := self.task_manager.get_generation_queue_rejection():
        _code, message = rejection
        yield event.plain_result(f"❌ 生图任务提交失败: {message}")
        return

    task_id = new_task_id()
    try:
        images_data: list[ImageData] | None = None
        images_data = await collect_command_reference_images(
            self.image_processor,
            event,
            template_images,
            task_id=task_id,
            required=edit,
        )
        if (
            images_data
            and not auto
            and not (
                session_generator.adapter.get_capabilities()
                & ImageCapability.IMAGE_TO_IMAGE
            )
        ):
            raise GenerationTaskCreationError(
                "invalid_reference_image", "当前模型不支持参考图"
            )
        reference_image_count = len(images_data or [])
        if auto:
            for candidate in rank_models(
                self.config_manager.catalog,
                prompt,
                session_model_key,
                reference_image_count,
                gif_requested or options.gif_requested,
                aspect_ratio,
                resolution,
                prefer_session=self.config_manager.prefer_session,
                edit=edit,
                pixels=pixels,
            ):
                try:
                    session_generator, session_model_key = (
                        self.prepare_generation_model(
                            user_id, requested_model=candidate
                        )
                    )
                    break
                except GenerationTaskCreationError:
                    continue
            else:
                raise GenerationTaskCreationError(
                    "model_not_found", "没有满足能力要求的可用自动路由模型"
                )

        if edit and (
            not reference_image_count
            or not self.config_manager.catalog.get(session_model_key, {}).get("edit")
        ):
            raise GenerationTaskCreationError(
                "rejected", "编辑需要参考图和支持编辑的模型"
            )
        self.create_generation_task(
            task_id=task_id,
            source="指令",
            prompt=prompt,
            images_data=images_data,
            unified_msg_origin=event.unified_msg_origin,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            image_count=image_count,
            is_usage_limit_admin=is_usage_limit_admin,
            preset=preset_or_persona,
            preset_label=preset_label,
            presets=matched_presets,
            personas=matched_personas,
            source_event=event,
            gif_requested=gif_requested or options.gif_requested,
            model=session_model_key,
            requested_model=session_model_key if choice else None,
            strict_edit=edit,
            pixels=pixels,
        )
    except GenerationTaskCreationError as exc:
        yield event.plain_result(f"❌ 生图任务提交失败: {exc.message}")
        return
    except Exception as exc:
        logger.exception(f"{log_prefix('Task', task_id)} 生图任务提交前处理失败")
        yield event.plain_result(
            f"❌ 生图任务提交失败: {safe_log_error_body(exc, 160)}"
        )
        return

    msg = self.format_start_task_message(
        prompt=prompt,
        reference_image_count=reference_image_count,
        image_count=image_count,
        preset=preset_or_persona,
        preset_label=preset_label,
        presets=matched_presets,
        personas=matched_personas,
        aspect_ratio=aspect_ratio,
        resolution=resolution,
        task_id=task_id,
        model=session_model_key,
    )
    if auto and self.config_manager.show_route:
        p = self.config_manager.catalog[session_model_key]
        hits = [
            v for v in p["tags"] + p["aliases"] if v.casefold() in prompt.casefold()
        ]
        reason = "匹配 " + "、".join(hits) if hits else "满足能力要求"
        msg = f"{msg or ''}\n自动选择：{session_model_key}（{reason}，优先级 {p['priority']}）".strip()
    if msg:
        yield event.plain_result(msg)
