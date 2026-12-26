"""Generate command handlers."""

from __future__ import annotations

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from ..commands.parser import parse_command
from ..generation.quoted_text import collect_quoted_text, has_quoted_text_source
from ..generation.submission import GenerationRequest
from ..references.collector import (
    collect_command_reference_images,
)
from ..routing.catalog import (
    matched_terms,
)
from ..shared.logging import (
    log_prefix,
    mask_sensitive,
    safe_log_error_body,
)
from ..tasks.ids import new_task_id
from ..tasks.models import (
    GenerationTaskCreationError,
)

LOG = log_prefix("Command")


async def generate_image_command(self, event: AstrMessageEvent):
    """Handle the image generation command."""
    # Command replies must not fall through to the default LLM request.
    event.stop_event()
    user_id = event.unified_msg_origin
    is_usage_limit_admin = self.commands.is_usage_limit_admin(event)

    user_input = (event.message_str or "").strip()
    masked_uid = mask_sensitive(user_id)
    logger.debug(f"{LOG} 收到生图指令: 用户={masked_uid}，输入长度={len(user_input)}")

    try:
        parsed = parse_command(
            user_input,
            self.config_manager.command_index,
            event.get_extra("image_generation_shortcut"),
        )
    except (ValueError, GenerationTaskCreationError) as exc:
        yield event.plain_result(f"❌ {getattr(exc, 'message', str(exc))}")
        return
    quoted = await collect_quoted_text(event) if has_quoted_text_source(event) else ""
    if not (parsed.prompt or parsed.presets or parsed.personas or quoted):
        yield event.plain_result(
            self.commands.format_image_command_help(
                current_model=self.router.resolve_session_model(user_id)[0]
            )
        )
        return
    task_id = new_task_id()

    async def collect(template_images, _generator):
        return await collect_command_reference_images(
            self.image_processor,
            event,
            template_images,
            task_id=task_id,
            required=parsed.edit,
        )

    try:
        record = await self.submission.submit(
            GenerationRequest(
                task_id=task_id,
                source="指令",
                prompt=parsed.prompt,
                quoted_text=quoted,
                unified_msg_origin=user_id,
                aspect_ratio=parsed.ratio,
                resolution=parsed.resolution,
                image_count=parsed.count,
                is_usage_limit_admin=is_usage_limit_admin,
                presets=list(parsed.presets),
                personas=list(parsed.personas),
                source_event=event,
                gif_requested=parsed.gif,
                requested_model=parsed.model,
                named_model=parsed.named_model,
                strict_edit=parsed.edit,
                pixels=parsed.pixels,
            ),
            collect,
        )
    except GenerationTaskCreationError as exc:
        if exc.code == "rate_limited":
            if exc.message:
                yield event.plain_result(exc.message)
            return
        yield event.plain_result(f"❌ 生图任务提交失败: {exc.message}")
        return
    except Exception as exc:
        logger.exception(f"{log_prefix('Task', task_id)} 生图任务提交前处理失败")
        yield event.plain_result(
            f"❌ 生图任务提交失败: {safe_log_error_body(exc, 160)}"
        )
        return

    session_model_key = record.model
    msg = self.commands.format_start_task_message(
        prompt=record.prompt,
        reference_image_count=record.reference_image_count,
        image_count=record.requested_count,
        preset=record.preset,
        preset_label=record.preset_label,
        presets=list(parsed.presets),
        personas=list(parsed.personas),
        aspect_ratio=record.aspect_ratio,
        resolution=record.resolution,
        task_id=task_id,
        model=session_model_key,
    )
    if record.route_scope == "auto" and self.config_manager.show_route:
        p = self.config_manager.catalog[session_model_key]
        hits = matched_terms(p, record.prompt)
        reason = "匹配 " + "、".join(hits) if hits else "满足能力要求"
        msg = f"{msg or ''}\n自动选择：{session_model_key}（{reason}，优先级 {p['priority']}）".strip()
    if msg:
        yield event.plain_result(msg)
