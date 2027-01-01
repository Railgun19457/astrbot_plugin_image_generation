"""LLM callable preset and persona tools."""

from __future__ import annotations

from typing import Any

from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.tool import FunctionTool, ToolExecResult
from astrbot.core.astr_agent_context import AstrAgentContext
from pydantic import Field
from pydantic.dataclasses import dataclass as pydantic_dataclass

from ..shared.logging import log_prefix, redact_urls, safe_log_text
from ..templates.prompts import find_named_entry
from .context import extract_event
from .payloads import json_dumps, tool_error
from .preset_text import (
    ASPECT_RATIO_OPTIONS,
    RESOLUTION_OPTIONS,
    normalize_preset_edit_action,
    normalize_preset_query_category,
    validate_preset_options,
)

LOG = log_prefix("LLMTool")


def _preset_detail_payload(name: str, preset: Any) -> dict[str, Any]:
    """Serialize one preset detail without exposing local admin file paths."""
    payload: dict[str, Any] = {
        "ok": True,
        "category": "preset",
        "name": name,
        "prompt": redact_urls(preset.prompt),
        "has_reference_image": bool(preset.image),
    }
    if preset.aspect_ratio:
        payload["aspect_ratio"] = preset.aspect_ratio
    if preset.resolution:
        payload["resolution"] = preset.resolution
    return payload


def _persona_detail_payload(name: str, persona: Any) -> dict[str, Any]:
    """Serialize one persona detail without exposing local admin file paths."""
    return {
        "ok": True,
        "category": "persona",
        "name": name,
        "prompt": redact_urls(persona.prompt),
        "reference_image_count": len(persona.references),
    }


@pydantic_dataclass
class PresetQueryTool(FunctionTool[AstrAgentContext]):
    """Preset and persona query tool callable by the LLM."""

    name: str = "query_image_presets"
    description: str = (
        "查询可用的生图预设或人设，返回 JSON。省略 name 返回名称和摘要列表；"
        "填写 name 查看指定项详情。结果名称可用于 generate_image 的 preset 或 persona 参数。"
    )
    parameters: dict = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "查询类别：preset 查询生图预设，persona 查询人设。默认 preset。",
                    "enum": ["preset", "persona"],
                    "default": "preset",
                },
                "name": {
                    "type": "string",
                    "description": "可选。填写后查看指定预设或人设详情；留空返回列表。",
                },
            },
            "required": [],
        }
    )

    plugin: Any = None

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> ToolExecResult:
        """Execute the preset/persona query tool call."""
        plugin = self.plugin
        if not plugin:
            return tool_error("plugin_not_initialized", "插件未正确初始化")

        event = extract_event(context)
        if (
            event
            and not plugin.usage_manager.is_limit_exempt(
                event.unified_msg_origin,
                is_admin=plugin.commands.is_usage_limit_admin(event),
            )
            and plugin.usage_manager.is_session_blocked(event.unified_msg_origin)
        ):
            return tool_error(
                "session_blocked",
                plugin.config_manager.usage_settings.blacklist_block_message
                or "当前会话无法使用生图功能",
            )

        category = normalize_preset_query_category(
            str(kwargs.get("category", "preset") or "preset")
        )
        name = str(kwargs.get("name", "") or "").strip()

        if category == "persona":
            if name:
                matched_name = find_named_entry(plugin.config_manager.personas, name)
                if not matched_name:
                    return tool_error("persona_not_found", f"人设不存在: {name}")
                return json_dumps(
                    _persona_detail_payload(
                        matched_name, plugin.config_manager.personas[matched_name]
                    )
                )

            items = []
            for persona_name, persona in plugin.config_manager.personas.items():
                entry: dict[str, Any] = {
                    "name": persona_name,
                    "reference_image_count": len(persona.references),
                }
                if summary := safe_log_text(redact_urls(persona.prompt), 64):
                    entry["summary"] = summary
                items.append(entry)
            return json_dumps({"ok": True, "category": "persona", "items": items})

        if name:
            matched_name = find_named_entry(plugin.config_manager.presets, name)
            if not matched_name:
                return tool_error("preset_not_found", f"预设不存在: {name}")
            return json_dumps(
                _preset_detail_payload(
                    matched_name, plugin.config_manager.presets[matched_name]
                )
            )

        items = []
        for preset_name, preset in plugin.config_manager.presets.items():
            entry = {
                "name": preset_name,
                "has_reference_image": bool(preset.image),
            }
            if preset.aspect_ratio:
                entry["aspect_ratio"] = preset.aspect_ratio
            if preset.resolution:
                entry["resolution"] = preset.resolution
            if summary := safe_log_text(redact_urls(preset.prompt), 64):
                entry["summary"] = summary
            items.append(entry)
        return json_dumps({"ok": True, "category": "preset", "items": items})


@pydantic_dataclass
class PresetEditTool(FunctionTool[AstrAgentContext]):
    """Preset editing tool callable by the LLM."""

    name: str = "edit_image_presets"
    description: str = "创建、覆盖或删除生图预设，返回 JSON。仅编辑预设，不编辑人设。"
    parameters: dict = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "create_preset 创建或覆盖预设；delete_preset 删除预设。",
                    "enum": ["create_preset", "delete_preset"],
                },
                "name": {
                    "type": "string",
                    "description": "预设名称。",
                },
                "prompt": {
                    "type": "string",
                    "description": "create_preset 时必填的预设提示词。",
                },
                "aspect_ratio": {
                    "type": "string",
                    "description": f"可选。预设宽高比，可选值：{'、'.join(ASPECT_RATIO_OPTIONS)}。",
                },
                "resolution": {
                    "type": "string",
                    "description": f"可选。预设分辨率，可选值：{'、'.join(RESOLUTION_OPTIONS)}。",
                },
                "reference_image": {
                    "type": "string",
                    "description": "可选。预设参考图，支持 http(s) 图片 URL。",
                },
            },
            "required": ["action", "name"],
        }
    )

    plugin: Any = None

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> ToolExecResult:
        """Execute the preset editing tool call."""
        plugin = self.plugin
        if not plugin:
            return tool_error("plugin_not_initialized", "插件未正确初始化")

        event = extract_event(context)
        if (
            event
            and not plugin.usage_manager.is_limit_exempt(
                event.unified_msg_origin,
                is_admin=plugin.commands.is_usage_limit_admin(event),
            )
            and plugin.usage_manager.is_session_blocked(event.unified_msg_origin)
        ):
            return tool_error(
                "session_blocked",
                plugin.config_manager.usage_settings.blacklist_block_message
                or "当前会话无法使用生图功能",
            )

        action = normalize_preset_edit_action(
            str(kwargs.get("action", "create_preset") or "")
        )
        name = str(kwargs.get("name", "") or "").strip()
        if not name:
            return tool_error("invalid_argument", "请提供预设名称")

        if action == "create_preset":
            prompt = str(kwargs.get("prompt", "") or "").strip()
            if not prompt:
                return tool_error("invalid_argument", "请提供预设提示词")
            ratio = str(kwargs.get("aspect_ratio", "") or "").strip()
            size = str(kwargs.get("resolution", "") or "").strip()
            if error := validate_preset_options(ratio, size):
                return tool_error("invalid_argument", error)
            existed = find_named_entry(plugin.config_manager.presets, name) is not None
            try:
                plugin.config_manager.save_preset_template(
                    name=name,
                    prompt=prompt,
                    aspect_ratio=ratio if "aspect_ratio" in kwargs else None,
                    resolution=size if "resolution" in kwargs else None,
                    image=str(kwargs["reference_image"] or "")
                    if "reference_image" in kwargs
                    else None,
                )
            except ValueError as exc:
                return tool_error("preset_save_failed", str(exc))
            return json_dumps(
                {
                    "ok": True,
                    "action": "create_preset",
                    "name": name,
                    "overwritten": existed,
                }
            )

        if action == "delete_preset":
            matched_name = find_named_entry(plugin.config_manager.presets, name)
            if not matched_name:
                return tool_error("preset_not_found", f"预设不存在: {name}")
            try:
                plugin.config_manager.delete_preset(matched_name)
            except ValueError as exc:
                return tool_error("preset_delete_failed", str(exc))
            return json_dumps(
                {
                    "ok": True,
                    "action": "delete_preset",
                    "name": matched_name,
                }
            )

        return tool_error(
            "invalid_action",
            "不支持的操作，请使用 create_preset 或 delete_preset",
        )
