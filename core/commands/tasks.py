"""Tasks command handlers."""

from __future__ import annotations

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from ..shared.logging import (
    log_prefix,
    mask_sensitive,
    safe_log_text,
)

LOG = log_prefix("Command")


async def image_task_command(self, event: AstrMessageEvent, task_id: str = ""):
    """Show image generation tasks or one task detail."""
    # Command replies must not fall through to the default LLM request.
    event.stop_event()
    user_id = event.unified_msg_origin
    task_id = (task_id or "").strip()

    if task_id:
        is_admin = self.commands.is_usage_limit_admin(event)
        record = self.commands.resolve_task_reference(
            user_id,
            task_id,
            include_finished=True,
            allow_other_sessions=is_admin,
        )
        if not record:
            if task_id.isdigit():
                yield event.plain_result(
                    "❌ 未找到编号对应的进行中任务；已结束任务请使用完整任务ID查看"
                )
                return
            yield event.plain_result(f"❌ 任务不存在或已被清理: {task_id}")
            return
        if (
            record.unified_msg_origin != user_id
            and not self.commands.is_usage_limit_admin(event)
        ):
            yield event.plain_result("❌ 不能查看其他会话的生图任务")
            return
        yield event.plain_result(self.commands.format_task_detail(record))
        return

    records = self.task_manager.list_generation_tasks(
        unified_msg_origin=user_id,
        include_finished=False,
        limit=10,
    )
    yield event.plain_result(self.commands.format_task_list(records))


async def cancel_image_task_command(self, event: AstrMessageEvent, task_id: str = ""):
    """Cancel one image generation task."""
    # Command replies must not fall through to the default LLM request.
    event.stop_event()
    task_id = (task_id or "").strip()
    if not task_id:
        active_records = self.task_manager.list_generation_tasks(
            unified_msg_origin=event.unified_msg_origin,
            include_finished=False,
            limit=5,
        )
        if active_records:
            yield event.plain_result(
                "❌ 请提供要取消的编号或任务ID\n"
                + self.commands.format_task_list(active_records)
            )
        else:
            yield event.plain_result("📭 当前没有可取消的生图任务")
        return

    record = self.commands.resolve_active_task_reference(
        event.unified_msg_origin, task_id
    )
    if not record:
        yield event.plain_result(
            f"❌ 未找到对应的进行中任务，请检查编号或任务ID: {task_id}"
        )
        return

    _, message = self.task_manager.cancel_generation_task(
        record.task_id,
        unified_msg_origin=event.unified_msg_origin,
    )
    logger.debug(
        f"{log_prefix('Task', record.task_id)} 用户请求取消任务: "
        f"用户={mask_sensitive(event.unified_msg_origin)}，结果={safe_log_text(message)}"
    )
    yield event.plain_result(message)
