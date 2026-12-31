"""LLM callable image generation and model listing tools."""

from __future__ import annotations

import asyncio
from typing import Any

from astrbot.api import logger
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.runtime import get_agent_permissions
from astrbot.core.agent.tool import FunctionTool, ToolExecResult
from astrbot.core.agent_wakeup import wake_main_agent
from astrbot.core.astr_agent_context import AstrAgentContext
from astrbot.core.platform.message_session import MessageSession
from astrbot.core.utils.active_event_registry import active_event_registry
from mcp.types import CallToolResult, TextContent
from pydantic import Field
from pydantic.dataclasses import dataclass as pydantic_dataclass

from ..config.manager import LLM_TOOL_TASK_MANAGEMENT
from ..generation.submission import GenerationRequest
from ..references.collector import (
    ContextReferenceImageNotFoundError,
    collect_tool_reference_images,
    extract_latest_user_context_images,
    normalize_string_items,
    parse_task_references,
)
from ..shared.logging import log_prefix, redact_urls, safe_log_error_body
from ..shared.types import ImageCapability, ImageData
from ..tasks.ids import new_task_id
from ..tasks.models import (
    GenerationTask,
    GenerationTaskCreationError,
    GenerationTaskStatus,
)
from .artifacts import allowed_artifact_roots
from .context import extract_event
from .payloads import (
    WAKEUP_SYSTEM_REMINDER,
    build_wakeup_event_payload,
    json_dumps,
    tool_error,
)
from .preset_text import (
    ASPECT_RATIO_OPTIONS,
    RESOLUTION_OPTIONS,
)

LOG = log_prefix("LLMTool")

_RETRYABLE_CREATION_CODES = frozenset(
    {"rate_limited", "queue_full", "task_manager_closed"}
)


def _can_schedule_wakeup(plugin: Any, event: Any) -> tuple[bool, str]:
    """Verify whether ``wake_main_agent`` can target the current event's session."""
    umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
    if not umo:
        return False, "当前会话缺少有效的消息来源标识，不支持完成回调"
    try:
        session = MessageSession.from_str(umo)
    except ValueError:
        return False, "当前会话标识格式不支持完成回调"
    try:
        platform = plugin.context.get_platform_inst(session.platform_id)
    except (AttributeError, RuntimeError, ValueError):
        return False, "当前平台适配器状态异常，无法在完成后唤醒会话"
    if platform is None:
        return False, "当前平台适配器不可用，无法在完成后唤醒会话"
    return True, ""


def _resolve_delivery_policy(
    plugin: Any,
    event: Any,
    *,
    allow_send: bool,
    agent_delivery_enabled: bool,
    task_tool_enabled: bool,
    requested_mode: Any,
) -> tuple[str, bool, bool, str | None]:
    """Resolve effective ``(delivery_mode, auto_send, will_notify, error_json)``."""
    raw_mode = str(requested_mode or "").strip().lower()
    if raw_mode and raw_mode != "silent":
        return (
            "",
            False,
            False,
            tool_error(
                "delivery_mode_unavailable",
                "不支持通过参数覆盖管理员投递策略，仅支持省略或使用 silent",
            ),
        )
    if raw_mode == "silent":
        if not task_tool_enabled or not allow_send:
            return (
                "",
                False,
                False,
                tool_error(
                    "delivery_mode_unavailable",
                    "静默生成需要启用生图任务工具且当前调用允许后台回调",
                ),
            )
        mode = "silent"
    elif not allow_send:
        return "none", False, False, None
    elif not (agent_delivery_enabled and task_tool_enabled):
        return "direct", True, False, None
    else:
        mode = "agent"

    can_wake, reason = _can_schedule_wakeup(plugin, event)
    if not can_wake:
        return "", False, False, tool_error("delivery_mode_unavailable", reason)
    return mode, False, True, None


async def _notify_generation_completion(
    plugin: Any,
    event: Any,
    record: GenerationTask,
    *,
    role: str,
    session: Any,
    stop: asyncio.Event,
) -> None:
    """Wait for one task and resume its original agent session at most once."""
    task_id = record.task_id
    try:
        final = await plugin.task_manager.wait_generation_task_done(task_id)
    except asyncio.CancelledError:
        if (
            record.is_active
            and not plugin.task_manager.is_preserving_active_tasks_for_reload()
        ):
            plugin.task_manager.cancel_generation_task(
                task_id, unified_msg_origin=event.unified_msg_origin
            )
        raise

    if final is None or stop.is_set():
        return
    if plugin.task_manager.is_shutting_down():
        return
    if (
        final.status == GenerationTaskStatus.CANCELLED
        and final.delivery_mode == "agent"
        and final.runtime.caller_cancel_confirmed
    ):
        return

    event_text = json_dumps(build_wakeup_event_payload(final))
    try:
        await wake_main_agent(
            plugin.context,
            umo=record.unified_msg_origin,
            source="background_task",
            source_id=task_id,
            user_prompt=WAKEUP_SYSTEM_REMINDER,
            role=role,
            agent_session=session,
            source_event=event,
            stop_signal=stop,
            tool_result=(
                "generate_image",
                CallToolResult(content=[TextContent(type="text", text=event_text)]),
            ),
        )
    except Exception as exc:
        reason = safe_log_error_body(redact_urls(exc), 160)
        logger.warning(
            f"{log_prefix('LLMTool', task_id)} 生图完成唤醒会话失败: {reason}"
        )
        plugin.task_manager.record_callback_error(final, reason)


async def _start_generation_task(
    plugin: Any,
    event: Any,
    *,
    agent_context: Any = None,
    allow_send: bool = True,
    agent_delivery_enabled: bool = False,
    requested_delivery_mode: Any = None,
    pixels: str = "",
    strict_edit: bool = False,
    negative_prompt: str | None = None,
    parameters: dict | None = None,
    gif_requested: bool = False,
    prompt: str,
    aspect_ratio: str,
    resolution: str,
    reference_images: Any = None,
    context_images: Any = None,
    cached_context_images: list[ImageData] | None = None,
    use_context_images: bool = False,
    avatar_references: Any = None,
    task_references: Any = None,
    presets: list[str] | None = None,
    personas: list[str] | None = None,
    image_count: int = 1,
    model: str | None = None,
) -> ToolExecResult:
    """Validate request, collect references, and schedule image generation."""
    task_tool_enabled = plugin.config_manager.is_llm_tool_enabled(
        LLM_TOOL_TASK_MANAGEMENT
    )
    delivery_mode, auto_send, will_notify, policy_error = _resolve_delivery_policy(
        plugin,
        event,
        allow_send=allow_send,
        agent_delivery_enabled=agent_delivery_enabled,
        task_tool_enabled=task_tool_enabled,
        requested_mode=requested_delivery_mode,
    )
    if policy_error is not None:
        return policy_error

    try:
        parsed_task_refs = parse_task_references(task_references)
    except GenerationTaskCreationError as exc:
        return tool_error(exc.code, exc.message)
    if parsed_task_refs and not task_tool_enabled:
        return tool_error(
            "task_tool_disabled",
            "生图任务工具未启用，无法引用历史任务产物",
        )

    role = "member"
    session = None
    stop = None
    if will_notify:
        if agent_context is not None:
            role = get_agent_permissions(agent_context).role.value
            session = getattr(agent_context.context, "agent_session", None)
        stop = active_event_registry.get_background_stop_signal(event)
        if stop.is_set():
            return tool_error("request_stopped", "当前请求已停止，未提交生图任务")

    task_id = new_task_id()
    artifact_roots = allowed_artifact_roots(plugin)
    has_explicit_refs = bool(use_context_images or reference_images or parsed_task_refs)

    async def collect(template_images, generator):
        capabilities = generator.adapter.get_capabilities() if generator else None
        try:
            images_data = await collect_tool_reference_images(
                plugin.image_processor,
                event,
                capabilities=capabilities,
                reference_images=reference_images,
                context_images=context_images,
                cached_context_images=cached_context_images,
                use_context_images=use_context_images,
                avatar_references=avatar_references,
                template_images=template_images,
                task_references=parsed_task_refs,
                task_manager=plugin.task_manager,
                artifact_roots=artifact_roots,
                task_id=task_id,
            )
        except (ContextReferenceImageNotFoundError, GenerationTaskCreationError):
            raise
        except Exception as exc:
            raise GenerationTaskCreationError(
                "invalid_reference_image", "参考图获取失败，请重新发送"
            ) from exc

        if has_explicit_refs and not images_data:
            raise ContextReferenceImageNotFoundError

        return images_data

    try:
        record = await plugin.submission.submit(
            GenerationRequest(
                task_id=task_id,
                source="LLM工具",
                prompt=prompt,
                unified_msg_origin=event.unified_msg_origin,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                image_count=image_count,
                is_usage_limit_admin=plugin.commands.is_usage_limit_admin(event),
                presets=presets,
                personas=personas,
                source_event=event,
                pixels=pixels,
                strict_edit=strict_edit,
                negative_prompt=negative_prompt,
                parameters={} if parameters is None else parameters,
                gif_requested=gif_requested,
                requested_model=model,
                agent_delivery=delivery_mode == "agent",
                auto_send=auto_send,
                allow_send=allow_send and delivery_mode != "silent",
                delivery_mode=delivery_mode,
            ),
            collect,
        )
    except GenerationTaskCreationError as exc:
        return tool_error(
            exc.code,
            exc.message,
            retryable=exc.code in _RETRYABLE_CREATION_CODES,
        )
    except ContextReferenceImageNotFoundError:
        return tool_error(
            "reference_image_not_found",
            "未找到可用参考图",
            retryable=False,
            suggestion="请用户重新发送或引用图片",
        )
    except Exception:
        logger.exception(f"{log_prefix('LLMTool', task_id)} 生图任务提交前处理失败")
        return tool_error("submission_failed", "提交生图任务失败，请联系管理员检查日志")

    notification = "none"
    if stop is not None:
        waiter = plugin.create_background_task(
            _notify_generation_completion(
                plugin, event, record, role=role, session=session, stop=stop
            ),
            name=f"image_notify_{task_id}",
        )
        active_event_registry.register_background_task(event, waiter)
        notification = "on_completion"

    snapshot = record.snapshot()
    payload: dict[str, Any] = {
        "ok": True,
        "task_id": snapshot.task_id,
        "status": snapshot.status.value,
        "requested_count": snapshot.requested_count,
        "delivery_mode": snapshot.delivery_mode,
        "notification": notification,
    }
    if snapshot.model:
        payload["model"] = snapshot.model
    if record.route_id:
        payload["route_id"] = record.route_id
    return json_dumps(payload)


@pydantic_dataclass
class ImageGenerationTool(FunctionTool[AstrAgentContext]):
    """Unified image generation tool callable by the LLM."""

    agent_delivery: bool = False
    name: str = "generate_image"
    description: str = (
        "提交异步生图任务并立即返回包含 task_id 的 JSON。"
        "提交成功不代表已出图。delivery_mode 为 direct 时插件自动发图。"
        "notification 为 on_completion 时会在任务结束后唤醒你，无需轮询。"
    )
    parameters: dict = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "pixels": {
                    "type": "string",
                    "description": "原生像素尺寸，例如 1024x1024",
                },
                "strict_edit": {
                    "type": "boolean",
                    "description": "需要修改底图时设为真，仅参考风格时关闭",
                },
                "negative_prompt": {
                    "type": "string",
                    "description": "负面提示词。仅支持此能力的模型可用，空文本清除默认值",
                },
                "parameters": {
                    "type": "object",
                    "description": "模型声明允许的单次参数，如 steps、cfg_scale",
                },
                "gif": {
                    "type": "boolean",
                    "description": "用户明确要求 GIF 动图时开启。",
                },
                "prompt": {
                    "type": "string",
                    "description": "生图提示词。设置 preset 或 persona 时可留空。",
                },
                "model": {
                    "type": "string",
                    "description": "可选。指定生图模型标识、别名或 @route/ 路由 ID（可从 list_image_models 获取）；省略时使用当前会话模型。",
                },
                "preset": {
                    "type": "string",
                    "description": "可选。一个或多个预设名称，空格分隔。",
                },
                "persona": {
                    "type": "string",
                    "description": "可选。一个或多个已配置人设名称，空格分隔。用于角色出镜或自拍。引用真实账号头像请用 avatar_references。",
                },
                "aspect_ratio": {
                    "type": "string",
                    "description": "图片宽高比，不确定时使用 '不指定'。",
                    "enum": ASPECT_RATIO_OPTIONS,
                    "default": "不指定",
                },
                "resolution": {
                    "type": "string",
                    "description": "图片分辨率，不确定时使用 '不指定'。",
                    "enum": RESOLUTION_OPTIONS,
                    "default": "不指定",
                },
                "image_count": {
                    "type": "integer",
                    "description": "本次任务生成的图片数量。",
                    "minimum": 1,
                    "default": 1,
                },
                "avatar_references": {
                    "type": "array",
                    "description": "可选。头像参考列表。'self' 表示机器人自己的头像，'sender' 表示消息发送者的头像，也可直接填写 QQ 号或当前 QQ 官机的 32 位 OpenID。",
                    "items": {"type": "string"},
                },
                "reference_images": {
                    "type": "array",
                    "description": "可选。网络图片 URL 列表。",
                    "items": {"type": "string"},
                },
                "task_references": {
                    "type": "array",
                    "description": "可选。按顺序引用本人历史生图任务的已审核原图继续改图，每项包含 task_id 和从 1 开始的 index。",
                    "items": {
                        "type": "object",
                        "properties": {
                            "task_id": {"type": "string"},
                            "index": {"type": "integer", "minimum": 1},
                        },
                        "required": ["task_id", "index"],
                    },
                },
                "use_context_images": {
                    "type": "boolean",
                    "description": "需要当前消息、引用消息或近期聊天中的图片时设为 true。仅使用头像、模板或显式指定的参考图时无需开启。",
                },
                "delivery_mode": {
                    "type": "string",
                    "description": "可选。仅当用户明确要求只生成中间素材不发送到聊天时传 'silent'；普通生图请省略。",
                    "enum": ["silent"],
                },
            },
            "required": [],
        }
    )

    plugin: Any = None

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> ToolExecResult:
        """Execute the image generation tool call."""
        plugin = self.plugin
        if not plugin:
            return tool_error("plugin_not_initialized", "插件未正确初始化")

        prompt = str(kwargs.get("prompt", "") or "").strip()
        pixels = kwargs.get("pixels", "")
        strict_edit = kwargs.get("strict_edit") is True
        negative_prompt = kwargs.get("negative_prompt")
        parameters = kwargs.get("parameters")
        gif_requested = kwargs.get("gif") is True
        event = extract_event(context)
        if not event:
            logger.warning(f"{LOG} 工具调用上下文缺少事件。上下文类型: {type(context)}")
            return tool_error("missing_event", "无法获取当前消息上下文")

        raw_use_context_images = kwargs.get("use_context_images")
        if isinstance(raw_use_context_images, str):
            use_context_images = raw_use_context_images.strip().lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
        else:
            use_context_images = bool(raw_use_context_images)

        reference_images = normalize_string_items(kwargs.get("reference_images"))
        context_references: list[str] = []
        cached_context_images: list[ImageData] = []
        if use_context_images:
            history_messages = list(getattr(context, "messages", None) or [])
            # The current turn is appended to the live context before tools run.
            # Its images are collected from the event, so skip that trailing copy
            # and let an earlier cached image win over older history.
            if (
                history_messages
                and getattr(history_messages[-1], "role", None) == "user"
            ):
                history_messages = history_messages[:-1]
            if not event.get_group_id():
                context_references = extract_latest_user_context_images(
                    history_messages
                )
            if context_references:
                logger.debug(
                    f"{LOG} 已从聊天上下文选取最近一条用户消息中的 "
                    f"{len(context_references)} 张参考图"
                )
            else:
                logger.warning(f"{LOG} 已请求使用聊天上下文图片，但未找到可用图片")
            cache_getter = getattr(plugin, "get_recent_context_images", None)
            if callable(cache_getter):
                cached_context_images = cache_getter(event)
                if cached_context_images:
                    logger.debug(
                        f"{LOG} 已从会话缓存取得 {len(cached_context_images)} 张参考图"
                    )

        allow_send = bool(
            getattr(getattr(context, "context", None), "send_to_user", True)
        )
        return await _start_generation_task(
            plugin,
            event,
            agent_context=context,
            allow_send=allow_send,
            agent_delivery_enabled=self.agent_delivery,
            requested_delivery_mode=kwargs.get("delivery_mode"),
            prompt=prompt,
            pixels=pixels,
            strict_edit=strict_edit,
            negative_prompt=negative_prompt,
            parameters={} if parameters is None else parameters,
            gif_requested=gif_requested,
            aspect_ratio=kwargs.get("aspect_ratio") or "",
            resolution=kwargs.get("resolution") or "",
            reference_images=reference_images,
            context_images=context_references,
            cached_context_images=cached_context_images,
            use_context_images=use_context_images,
            avatar_references=kwargs.get("avatar_references"),
            task_references=kwargs.get("task_references"),
            presets=kwargs.get("preset"),
            personas=kwargs.get("persona"),
            image_count=kwargs.get("image_count")
            or plugin.config_manager.generation.default_image_count,
            model=kwargs.get("model"),
        )


def _safe_channel_capabilities(profile: dict[str, Any]) -> dict[str, Any]:
    """Extract allowlisted capability fields from one catalog profile."""
    caps: dict[str, Any] = {
        "text_to_image": bool(profile.get("text_to_image", True)),
        "references": str(profile.get("references", "none")),
        "edit": bool(profile.get("edit", False)),
        "negative_prompt": bool(profile.get("negative_prompt")),
        "gif": bool(profile.get("gif", False)),
        "supports_ratio": bool(profile.get("supports_ratio", False)),
        "supports_resolution": bool(profile.get("supports_resolution", False)),
        "supports_pixels": bool(profile["native"]),
    }
    specs = {
        k: {
            name: val
            for name, val in spec.items()
            if name in ("type", "min", "max", "options", "description")
        }
        for k, spec in profile.get("parameter_schema", {}).items()
        if spec.get("expose_to_llm") and spec.get("allow_override")
    }
    if specs:
        caps["parameters"] = specs
    if profile.get("min_refs"):
        caps["min_refs"] = int(profile["min_refs"])
    if profile.get("max_refs"):
        caps["max_refs"] = int(profile["max_refs"])
    if profile.get("aspect_ratios"):
        caps["aspect_ratios"] = list(profile["aspect_ratios"])
    if profile.get("resolutions"):
        caps["resolutions"] = list(profile["resolutions"])
    return caps


def _aggregate_capabilities(channels: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize available options. Each combination still needs a compatible channel."""
    flags = (
        "text_to_image",
        "edit",
        "negative_prompt",
        "gif",
        "supports_ratio",
        "supports_resolution",
        "supports_pixels",
    )
    caps: dict[str, Any] = {
        key: any(channel[key] for channel in channels) for key in flags
    }
    modes = {channel["references"] for channel in channels}
    caps["references"] = next(iter(modes)) if len(modes) == 1 else "optional"
    max_refs = max(channel.get("max_refs", 0) for channel in channels)
    if max_refs:
        caps["max_refs"] = max_refs
    for key in ("aspect_ratios", "resolutions"):
        values = dict.fromkeys(
            value for channel in channels for value in channel.get(key, ())
        )
        if values:
            caps[key] = list(values)
    return caps


@pydantic_dataclass
class ImageModelListTool(FunctionTool[AstrAgentContext]):
    """List configured image models and the effective model for the session."""

    name: str = "list_image_models"
    description: str = (
        "查询当前会话模型、默认模型、自动路由及可用逻辑模型与能力，返回 JSON。"
        "逻辑模型能力汇总了各渠道的选项，组合使用时需同一渠道支持。模型 ID、别名或路由 ID 可用于 generate_image 的 model 参数。"
    )
    parameters: dict = Field(
        default_factory=lambda: {"type": "object", "properties": {}, "required": []}
    )

    plugin: Any = None

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> ToolExecResult:
        """Read the current model choices without changing model bindings."""
        plugin = self.plugin
        if not plugin:
            return tool_error("plugin_not_initialized", "插件未正确初始化")

        event = extract_event(context)
        _, session_model, global_model = plugin.router.get_generation_models(
            event.unified_msg_origin if event else None
        )
        cfg = plugin.config_manager

        routes: list[dict[str, Any]] = []
        for route_key, meta in cfg.route_options.items():
            entry: dict[str, Any] = {
                "id": route_key,
                "display_name": meta.get("display_name") or route_key,
                "availability": "conditional_on_request",
            }
            routes.append(entry)

        channels_by_logical: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for channel_key in cfg.available_models:
            profile = cfg.catalog.get(channel_key)
            if not profile:
                continue
            folded = profile["logical_id"].casefold()
            channels_by_logical.setdefault(folded, []).append((channel_key, profile))

        logical_models: list[dict[str, Any]] = []
        for logical_id in cfg.logical_models:
            members = channels_by_logical.get(logical_id.casefold(), [])
            if not members:
                continue
            first_profile = members[0][1]
            aliases = list(
                dict.fromkeys(
                    alias
                    for _, prof in members
                    for alias in (prof.get("aliases") or [])
                )
            )
            channel_entries = [
                {"id": key, "capabilities": _safe_channel_capabilities(prof)}
                for key, prof in members
            ]
            agg_caps = _aggregate_capabilities(
                [entry["capabilities"] for entry in channel_entries]
            )

            model_entry: dict[str, Any] = {
                "id": logical_id,
                "display_name": first_profile.get("display_name") or logical_id,
                "capabilities": agg_caps,
                "channels": channel_entries,
            }
            if aliases:
                model_entry["aliases"] = aliases
            logical_models.append(model_entry)

        payload: dict[str, Any] = {
            "ok": True,
            "default_model": global_model or None,
            "routes": routes,
            "logical_models": logical_models,
        }
        if event:
            payload["session_model"] = session_model or None
        return json_dumps(payload)


def adjust_tool_parameters(
    tool: FunctionTool[AstrAgentContext],
    capabilities: ImageCapability,
    *,
    task_tool_enabled: bool = True,
) -> None:
    """Adjust tool parameters dynamically based on adapter capabilities and switches."""
    props = tool.parameters.get("properties", {})

    unsupported_parameters = (
        (ImageCapability.ASPECT_RATIO, "aspect_ratio", "宽高比"),
        (ImageCapability.RESOLUTION, "resolution", "分辨率"),
    )
    for capability, key, label in unsupported_parameters:
        if not (capabilities & capability) and props.pop(key, None) is not None:
            logger.debug(f"{LOG} 适配器不支持{label}，已从工具参数中移除")

    if not (capabilities & ImageCapability.IMAGE_TO_IMAGE):
        for key in (
            "avatar_references",
            "reference_images",
            "task_references",
            "use_context_images",
        ):
            props.pop(key, None)
        logger.debug(f"{LOG} 适配器不支持参考图，已从工具参数中移除参考图相关参数")

    if not task_tool_enabled:
        for key in ("task_references", "delivery_mode"):
            props.pop(key, None)
        logger.debug(f"{LOG} 任务工具未启用，已从生图工具参数中移除历史引用与静默模式")


__all__ = (
    "ImageGenerationTool",
    "ImageModelListTool",
    "adjust_tool_parameters",
)
