"""LLM callable image generation tools."""

from __future__ import annotations

from typing import Any

from astrbot.api import logger
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.tool import FunctionTool, ToolExecResult
from astrbot.core.astr_agent_context import AstrAgentContext
from pydantic import Field
from pydantic.dataclasses import dataclass as pydantic_dataclass

from ..shared.logging import (
    log_prefix,
)
from .context import extract_event
from .preset_text import (
    normalize_task_action,
)

LOG = log_prefix("LLMTool")


@pydantic_dataclass
class ImageTaskTool(FunctionTool[AstrAgentContext]):
    """Image task management tool callable by the LLM."""

    name: str = "manage_image_tasks"
    description: str = (
        "管理当前会话的生图任务。list 列出正在进行的任务；"
        "detail 查看进行中或已结束任务的详情；cancel 取消仍在排队或运行中的任务。"
        "deliver 只用于后台生图工具明确要求投递的本次任务。已发送的结果不要重复发送。"
    )
    parameters: dict = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "操作类型。list 查看任务列表；detail 查看任务详情；cancel 取消任务。默认 list。",
                    "enum": ["list", "detail", "cancel", "deliver"],
                    "default": "list",
                },
                "task": {
                    "type": "string",
                    "description": "任务编号或任务ID。detail 和 cancel 时填写；编号取自 list 的结果，已结束任务只能用任务ID。",
                },
            },
            "required": [],
        }
    )

    plugin: Any = None

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> ToolExecResult:
        """Execute the image task management tool call."""
        plugin = self.plugin
        if not plugin:
            return "❌ 插件未正确初始化 (Plugin instance missing)"

        event = extract_event(context)
        if not event:
            logger.warning(
                f"{LOG} 任务工具调用上下文缺少事件。上下文类型: {type(context)}"
            )
            return "❌ 无法获取当前消息上下文"

        unified_msg_origin = event.unified_msg_origin
        action = normalize_task_action(str(kwargs.get("action", "list") or "list"))
        task_ref = str(kwargs.get("task", "") or "").strip()

        from ..delivery.access import owns_task

        active = [
            r
            for r in plugin.task_manager.list_generation_tasks(
                unified_msg_origin=unified_msg_origin, include_finished=False, limit=500
            )
            if owns_task(r, event)
        ]
        if action == "list":
            return plugin.commands.format_task_list(active[:10])
        record = plugin.task_manager.get_generation_task(task_ref)
        if (
            not record
            and task_ref.isdigit()
            and len(task_ref) < 5
            and 1 <= int(task_ref) <= len(active)
        ):
            record = active[int(task_ref) - 1]
        if not record or not owns_task(record, event):
            return "找不到当前用户的任务，请核对任务 ID"
        if action == "detail":
            return plugin.commands.format_task_detail(record)
        if action == "deliver":
            if (
                record.source != "LLM工具"
                or record.auto_send
                or not record.artifacts
                or record.wakeup_meta.get("agent_delivery") is not True
            ):
                return "任务不允许工具投递"
            if not getattr(getattr(context, "context", None), "send_to_user", True):
                return "此调用不允许发送"
            sent, errors = await plugin.generation_executor.sender.send_artifacts(
                record
            )
            if errors:
                return "部分图片无法确认送达，请用户手动核对"
            return "已发送" if sent else "无待发送图片，请勿重复发送"
        if action == "cancel":
            return plugin.task_manager.cancel_generation_task(
                record.task_id, unified_msg_origin=unified_msg_origin
            )[1]
        return "未知操作"
