"""Command-side helpers shared by the image generation plugin.

Decorated command handlers must stay in ``main.py`` so the framework can map
their module back to the plugin. These helpers carry no decorators and are
mixed into the plugin class.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from astrbot.api import logger

from ..formatting.result import format_image_command_help as render_image_command_help
from ..formatting.result import format_start_task_message as render_start_task_message
from ..formatting.result import format_task_detail as render_task_detail
from ..formatting.result import format_task_list as render_task_list
from ..shared.logging import log_prefix
from ..tasks.models import GenerationTaskRecord

if TYPE_CHECKING:
    from ..config.manager import ConfigManager
    from ..tasks.manager import TaskManager

LOG = log_prefix("Plugin")


class CommandHandlerMixin:
    """Prompt parsing, task lookup, and result formatting for commands."""

    if TYPE_CHECKING:
        config_manager: ConfigManager
        task_manager: TaskManager

    def is_usage_limit_admin(self, event: Any) -> bool:
        """Return whether an event sender is an AstrBot admin for usage limits."""
        try:
            return bool(event.is_admin())
        except Exception:
            logger.exception(f"{LOG} 获取管理员状态失败，按普通用户处理")
            return False

    def normalize_image_count(self, value: Any) -> int:
        """Normalize requested image count using configured bounds."""
        try:
            count = int(value)
        except (TypeError, ValueError):
            count = self.config_manager.default_image_count
        return max(1, min(count, self.config_manager.max_image_count))

    def format_start_task_message(
        self,
        *,
        prompt: str,
        reference_image_count: int,
        image_count: int,
        preset: str | None,
        preset_label: str = "预设",
        presets: list[str] | None = None,
        personas: list[str] | None = None,
        aspect_ratio: str,
        resolution: str,
        task_id: str,
        model: str = "",
    ) -> str:
        """Render start-task message from configured template."""
        return render_start_task_message(
            self.config_manager,
            prompt=prompt,
            reference_image_count=reference_image_count,
            image_count=image_count,
            preset=preset,
            preset_label=preset_label,
            presets=presets,
            personas=personas,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            task_id=task_id,
            model=model,
        )

    def format_task_detail(self, record: GenerationTaskRecord) -> str:
        """Format one task record for command output."""
        details = [render_task_detail(record)]
        if record.native_size:
            details.append("请求尺寸：" + record.native_size)
        for index, status in record.remote_status().items():
            parts = [f"远端 #{index}: {status.get('stage', 'unknown')}"]
            for k, label in (
                ("progress", "进度"),
                ("position", "队列位置"),
                ("eta", "预计剩余秒"),
            ):
                if k in status:
                    parts.append(f"{label}: {status[k]}")
            details.append(" · ".join(parts))
        return "\n".join(details)

    def format_task_list(self, records: list[GenerationTaskRecord]) -> str:
        """Format a compact task list for command output."""
        return render_task_list(records)

    def format_image_command_help(self, *, current_model: str = "") -> str:
        """Format help text for the image generation command."""
        return render_image_command_help(
            self.config_manager,
            current_model=current_model,
        )

    def resolve_task_reference(
        self,
        unified_msg_origin: str,
        task_ref: str,
        *,
        include_finished: bool = False,
    ) -> GenerationTaskRecord | None:
        """Resolve a task id or active list number into a task for one session."""
        task_ref = task_ref.strip()
        if not task_ref:
            return None

        if task_ref.isdecimal():
            active_records = self.task_manager.list_generation_tasks(
                unified_msg_origin=unified_msg_origin,
                include_finished=False,
                limit=10,
            )
            index = int(task_ref) - 1
            if 0 <= index < len(active_records):
                return active_records[index]

        record = self.task_manager.get_generation_task(task_ref)
        if (
            record
            and record.unified_msg_origin == unified_msg_origin
            and (include_finished or record.is_active)
        ):
            return record
        return None

    def resolve_active_task_reference(
        self, unified_msg_origin: str, task_ref: str
    ) -> GenerationTaskRecord | None:
        """Resolve a task id or list number into an active task for one session."""
        return self.resolve_task_reference(
            unified_msg_origin,
            task_ref,
            include_finished=False,
        )
