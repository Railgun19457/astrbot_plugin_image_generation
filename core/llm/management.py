"""LLM callable image task management tool."""

from __future__ import annotations

from typing import Any

from astrbot.api import logger
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.tool import FunctionTool, ToolExecResult
from astrbot.core.astr_agent_context import AstrAgentContext
from mcp.types import CallToolResult, ImageContent, TextContent
from pydantic import Field
from pydantic.dataclasses import dataclass as pydantic_dataclass

from ..delivery.access import owns_task
from ..shared.logging import log_prefix, redact_urls, safe_log_error_body
from ..tasks.models import (
    GenerationTask,
    GenerationTaskItemStatus,
    GenerationTaskStatus,
)
from .artifacts import (
    INSPECT_MAX_IMAGES,
    build_artifact_entries,
    check_vision_support,
    parse_artifact_indices,
    render_artifact_previews,
)
from .context import extract_event
from .payloads import (
    build_task_error_info,
    disclosable_prompt_summary,
    disclosable_user_prompt,
    json_dumps,
    tool_error,
)
from .preset_text import normalize_task_action

LOG = log_prefix("LLMTool")

VALID_LIST_STATUSES = frozenset(
    {
        "",
        "active",
        "finished",
        "all",
        *(status.value for status in GenerationTaskStatus),
    }
)


def _list_item_payload(record: GenerationTask) -> dict[str, Any]:
    """Serialize one task summary entry for list results (never includes paths)."""
    snapshot = record.snapshot()
    artifacts = snapshot.artifacts
    generated_count = (
        len(artifacts)
        if snapshot.status == GenerationTaskStatus.SUCCEEDED
        else snapshot.result_count
    )
    sent_count = sum(1 for artifact in artifacts if artifact.delivery == "sent")
    entry: dict[str, Any] = {
        "task_id": snapshot.task_id,
        "status": snapshot.status.value,
        "prompt_summary": disclosable_prompt_summary(record, 64),
        "requested_count": snapshot.requested_count,
        "generated_count": generated_count,
        "sent_count": sent_count,
        "delivery_mode": snapshot.delivery_mode,
    }
    if snapshot.model:
        entry["model"] = snapshot.model
    return entry


def _owned_tasks(
    plugin: Any, event: Any, *, include_finished: bool
) -> list[GenerationTask]:
    return [
        record
        for record in plugin.task_manager.list_generation_tasks(
            unified_msg_origin=event.unified_msg_origin,
            include_finished=include_finished,
            limit=None,
        )
        if owns_task(record, event)
    ]


def _resolve_owned_task(
    plugin: Any, event: Any, task_ref: str
) -> GenerationTask | None:
    """Prefer exact IDs. Only legacy numeric indices require listing active tasks."""
    if not task_ref:
        return None
    record = plugin.task_manager.get_generation_task(task_ref)
    if record is not None:
        return record if owns_task(record, event) else None
    if len(task_ref) < 5 and task_ref.isdecimal():
        index = int(task_ref)
        active = _owned_tasks(plugin, event, include_finished=False)
        if 1 <= index <= len(active):
            return active[index - 1]
    return None


@pydantic_dataclass
class ImageTaskTool(FunctionTool[AstrAgentContext]):
    """Image task management tool callable by the LLM."""

    name: str = "manage_image_tasks"
    description: str = (
        "管理当前用户在本对话内的生图任务，返回 JSON（inspect 额外附带视觉预览）。"
        "list 列出任务摘要；detail 查看状态、耗时、错误及产物本地绝对路径；"
        "inspect 按编号查看最多 4 张候选图预览（需当前对话模型支持视觉）；"
        "deliver 仅用于 agent 模式，按编号发送原图。按 sent、already_sent 等列表判断送达情况，ok 仅表示调用成功。"
        "cancel 取消进行中任务。"
        "推荐使用 task_id 指定任务，已结束任务必须使用 task_id。"
    )
    parameters: dict = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "操作类型：list、detail、inspect、deliver 或 cancel。默认 list。",
                    "enum": ["list", "detail", "inspect", "deliver", "cancel"],
                    "default": "list",
                },
                "task": {
                    "type": "string",
                    "description": "任务 ID（推荐），进行中任务也兼容旧的活跃序号。detail、inspect、deliver、cancel 时必填。",
                },
                "status": {
                    "type": "string",
                    "description": "可选，仅用于 list。筛选 active、finished、all 或具体任务状态（queued/running/cancelling/succeeded/failed/cancelled）。",
                },
                "limit": {
                    "type": "integer",
                    "description": "可选，仅用于 list。限制返回总数，1 到 20。",
                    "minimum": 1,
                    "maximum": 20,
                },
                "indices": {
                    "type": "array",
                    "description": "可选，用于 inspect 或 deliver。从 1 开始的产物编号数组；inspect 单次最多 4 张，deliver 省略时发送全部待发送图片。",
                    "items": {"type": "integer", "minimum": 1},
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
            return tool_error("plugin_not_initialized", "插件未正确初始化")

        event = extract_event(context)
        if not event:
            logger.warning(
                f"{LOG} 任务工具调用上下文缺少事件。上下文类型: {type(context)}"
            )
            return tool_error("missing_event", "无法获取当前消息上下文")

        unified_msg_origin = event.unified_msg_origin
        action = normalize_task_action(str(kwargs.get("action", "list") or "list"))
        task_ref = str(kwargs.get("task", "") or "").strip()

        if action == "list":
            owned = _owned_tasks(plugin, event, include_finished=True)
            return self._handle_list(owned, kwargs)

        if action not in {"detail", "cancel", "inspect", "deliver"}:
            return tool_error(
                "invalid_action",
                f"不支持的操作: {action}",
                suggestion="请使用 list、detail、inspect、deliver 或 cancel",
            )

        record = _resolve_owned_task(plugin, event, task_ref)
        if record is None:
            return tool_error(
                "task_not_found",
                "未找到当前用户的任务，请核对 task_id",
            )

        if action == "detail":
            return await self._handle_detail(plugin, record)
        if action == "cancel":
            return self._handle_cancel(plugin, record, unified_msg_origin)
        if action == "inspect":
            return await self._handle_inspect(plugin, context, event, record, kwargs)
        return await self._handle_deliver(plugin, context, record, kwargs)

    def _handle_list(
        self,
        owned: list[GenerationTask],
        kwargs: dict[str, Any],
    ) -> str:
        raw_status = str(kwargs.get("status", "") or "").strip().lower()
        if raw_status not in VALID_LIST_STATUSES:
            return tool_error(
                "invalid_argument",
                f"不支持的任务状态筛选: {raw_status}",
            )

        raw_limit = kwargs.get("limit")
        explicit_limit: int | None = None
        if raw_limit is not None:
            if isinstance(raw_limit, bool) or not isinstance(raw_limit, int):
                return tool_error("invalid_argument", "limit 必须是正整数")
            if raw_limit < 1:
                return tool_error("invalid_argument", "limit 必须大于等于 1")
            explicit_limit = min(raw_limit, 20)

        active_owned = [record for record in owned if record.is_active]
        finished_owned = [record for record in owned if not record.is_active]

        if raw_status in {"", "all"}:
            if explicit_limit is None:
                selected = active_owned[:10] + finished_owned[:10]
                has_more = len(active_owned) > 10 or len(finished_owned) > 10
            else:
                ordered = active_owned + finished_owned
                selected = ordered[:explicit_limit]
                has_more = len(ordered) > explicit_limit
        elif raw_status == "active":
            cap = explicit_limit if explicit_limit is not None else 10
            selected = active_owned[:cap]
            has_more = len(active_owned) > cap
        elif raw_status == "finished":
            cap = explicit_limit if explicit_limit is not None else 10
            selected = finished_owned[:cap]
            has_more = len(finished_owned) > cap
        else:
            filtered = [record for record in owned if record.status.value == raw_status]
            cap = explicit_limit if explicit_limit is not None else 10
            selected = filtered[:cap]
            has_more = len(filtered) > cap

        return json_dumps(
            {
                "ok": True,
                "tasks": [_list_item_payload(record) for record in selected],
                "has_more": has_more,
            }
        )

    async def _handle_detail(self, plugin: Any, record: GenerationTask) -> str:
        snapshot = record.snapshot()
        stats = dict(snapshot.stats)
        artifacts = await build_artifact_entries(plugin, record)
        available_count = sum(1 for item in artifacts if item["available"])
        sent_count = sum(1 for item in artifacts if item["delivery"] == "sent")
        generated_count = (
            len(artifacts)
            if snapshot.status == GenerationTaskStatus.SUCCEEDED
            else snapshot.result_count
        )

        payload: dict[str, Any] = {
            "ok": True,
            "task_id": snapshot.task_id,
            "status": snapshot.status.value,
            "requested_count": snapshot.requested_count,
            "generated_count": generated_count,
            "available_count": available_count,
            "sent_count": sent_count,
            "delivery_mode": snapshot.delivery_mode,
            "queued_seconds": round(snapshot.queued_seconds, 2),
            "progress": {
                "total": stats["total"],
                "finished": stats["finished"],
                "succeeded": stats["succeeded"],
                "failed": stats["failed"],
                "cancelled": stats["cancelled"],
                "running": stats["running"],
                "pending": stats["pending"],
            },
            "artifacts": artifacts,
        }
        if prompt := disclosable_user_prompt(record):
            payload["prompt"] = prompt
        if snapshot.model:
            payload["model"] = snapshot.model
        if record.route_id:
            payload["route_id"] = record.route_id
        if snapshot.duration_seconds is not None:
            payload["duration_seconds"] = round(snapshot.duration_seconds, 2)

        if stats["failed"] and stats["total"] > 1:
            failures = []
            for item in sorted(snapshot.items, key=lambda entry: entry.index):
                if item.status != GenerationTaskItemStatus.FAILED:
                    continue
                failure_entry: dict[str, Any] = {
                    "index": item.index,
                    "message": safe_log_error_body(
                        redact_urls(item.error or "生成失败"), 120
                    ),
                }
                if item.error_code:
                    failure_entry["code"] = item.error_code
                failures.append(failure_entry)
            if failures:
                payload["item_failures"] = failures

        if snapshot.status == GenerationTaskStatus.FAILED or snapshot.error:
            payload["error"] = build_task_error_info(record)
        if snapshot.status == GenerationTaskStatus.FAILED:
            payload["failure_notification_sent"] = bool(
                snapshot.failure_notification_sent
            )
            if snapshot.failure_notification_status == "unknown":
                payload["failure_notification_status"] = "unknown"

        return json_dumps(payload)

    def _handle_cancel(
        self,
        plugin: Any,
        record: GenerationTask,
        unified_msg_origin: str,
    ) -> str:
        if not record.is_active:
            return tool_error(
                "task_not_cancellable",
                f"任务已结束，当前状态: {record.status.value}",
            )
        cancelled, message = plugin.task_manager.cancel_generation_task(
            record.task_id, unified_msg_origin=unified_msg_origin
        )
        if not cancelled:
            return tool_error("cancel_failed", message)
        record.runtime.caller_cancel_confirmed = True
        return json_dumps(
            {
                "ok": True,
                "task_id": record.task_id,
                "status": record.status.value,
                "upstream_may_still_bill": True,
            }
        )

    async def _handle_inspect(
        self,
        plugin: Any,
        context: ContextWrapper[AstrAgentContext],
        event: Any,
        record: GenerationTask,
        kwargs: dict[str, Any],
    ) -> ToolExecResult:
        if record.status != GenerationTaskStatus.SUCCEEDED or not record.artifacts:
            return tool_error(
                "artifacts_unavailable",
                "任务尚未生成可查看的已审核图片",
            )

        vision_ok, reason = check_vision_support(plugin, context, event)
        if not vision_ok:
            return tool_error(
                "vision_not_supported",
                reason,
                suggestion="当前模型无法查看图片预览，可通过 detail 查看元信息与原图路径",
            )

        artifacts = record.artifacts
        raw_indices = kwargs.get("indices")
        if raw_indices is None:
            if len(artifacts) > INSPECT_MAX_IMAGES:
                return tool_error(
                    "too_many_images",
                    f"该任务共有 {len(artifacts)} 张图片，单次预览最多支持 {INSPECT_MAX_IMAGES} 张，请通过 indices 指定编号",
                    suggestion="请分批传入不超过 4 个从 1 开始的编号",
                )
            target_indices = list(range(1, len(artifacts) + 1))
        else:
            target_indices, err = parse_artifact_indices(raw_indices, len(artifacts))
            if err or target_indices is None:
                return tool_error("invalid_indices", err or "indices 参数无效")
            if len(target_indices) > INSPECT_MAX_IMAGES:
                return tool_error(
                    "too_many_images",
                    f"单次预览最多支持 {INSPECT_MAX_IMAGES} 张图片，本次请求了 {len(target_indices)} 张",
                    suggestion="请分批传入不超过 4 个从 1 开始的编号",
                )

        previews, unavailable = await render_artifact_previews(
            plugin, record, target_indices
        )
        if not previews:
            return tool_error(
                "artifacts_unavailable",
                "指定的图片文件均不可用，无法生成预览",
                extra={"task_id": record.task_id, "unavailable": unavailable},
            )

        metadata_items = []
        for preview in previews:
            item = {
                "order": preview["order"],
                "artifact_id": preview["artifact_id"],
                "index": preview["index"],
                "available": True,
                "original_mime_type": preview["original_mime_type"],
                "original_width": preview["original_width"],
                "original_height": preview["original_height"],
                "preview_mime_type": preview["preview_mime_type"],
                "preview_width": preview["preview_width"],
                "preview_height": preview["preview_height"],
                "static_preview": preview["static_preview"],
                "delivery": preview["delivery"],
            }
            if preview["static_preview"]:
                item["preview_note"] = "动图首帧静态预览"
            metadata_items.append(item)

        blocks: list[TextContent | ImageContent] = [
            TextContent(
                type="text",
                text=json_dumps(
                    {
                        "ok": True,
                        "task_id": record.task_id,
                        "inspected": metadata_items,
                        "unavailable": unavailable,
                    }
                ),
            )
        ]
        for preview in previews:
            label = (
                f"Preview #{preview['order']} -> "
                f"artifact_id={preview['artifact_id']} (index={preview['index']})"
            )
            if preview["static_preview"]:
                label += " [static preview of animated image]"
            blocks.append(TextContent(type="text", text=label))
            blocks.append(
                ImageContent(
                    type="image",
                    data=preview["data_b64"],
                    mimeType=preview["preview_mime_type"],
                )
            )
        blocks.append(
            TextContent(
                type="text",
                text="缓存预览仅供选图，禁止转发。需要投递 AI 任务原图时请调用 manage_image_tasks 的 deliver，indices 使用原图 index。",
            )
        )
        return CallToolResult(content=blocks)

    async def _handle_deliver(
        self,
        plugin: Any,
        context: ContextWrapper[AstrAgentContext],
        record: GenerationTask,
        kwargs: dict[str, Any],
    ) -> str:
        if not getattr(getattr(context, "context", None), "send_to_user", True):
            return tool_error("delivery_forbidden", "当前调用不允许向用户发送消息")

        if (
            record.source != "LLM工具"
            or record.auto_send
            or record.status != GenerationTaskStatus.SUCCEEDED
            or not record.artifacts
            or record.delivery_mode != "agent"
            or record.wakeup_meta.get("agent_delivery") is not True
            or record.wakeup_meta.get("allow_send", True) is False
        ):
            return tool_error("delivery_not_allowed", "该任务不允许通过工具投递")

        artifacts = record.artifacts
        raw_indices = kwargs.get("indices")
        if raw_indices is None:
            pending_indices = [
                idx
                for idx, artifact in enumerate(artifacts, 1)
                if artifact.path not in record.delivered_paths
                and artifact.path not in record.runtime.in_flight
                and artifact.path not in record.sending_paths
            ]
            target_indices = (
                pending_indices
                if pending_indices
                else list(range(1, len(artifacts) + 1))
            )
        else:
            target_indices, err = parse_artifact_indices(raw_indices, len(artifacts))
            if err or target_indices is None:
                return tool_error("invalid_indices", err or "indices 参数无效")

        entries = await build_artifact_entries(plugin, record)
        index_by_path: dict[str, list[int]] = {}
        for idx, artifact in enumerate(artifacts, 1):
            index_by_path.setdefault(artifact.path, []).append(idx)

        already_sent: list[int] = []
        in_flight: list[int] = []
        unknown: list[int] = []
        failed: list[int] = []
        paths_to_send: list[str] = []

        for idx in target_indices:
            artifact = artifacts[idx - 1]
            path = artifact.path
            if path in record.delivered_paths:
                already_sent.append(idx)
            elif path in record.runtime.in_flight:
                in_flight.append(idx)
            elif path in record.sending_paths:
                unknown.append(idx)
            elif not entries[idx - 1]["available"]:
                failed.append(idx)
            else:
                paths_to_send.append(path)

        sent: list[int] = []
        if paths_to_send:
            outcome = await plugin.generation_executor.sender.send_batches(
                record, paths_to_send
            )
            requested_set = set(target_indices)

            def _collect_indices(paths: list[str], dest: list[int]) -> None:
                for path in paths:
                    for idx in index_by_path.get(path, ()):
                        if idx in requested_set and idx not in dest:
                            dest.append(idx)

            _collect_indices(outcome.sent_paths, sent)
            _collect_indices(outcome.already_sent_paths, already_sent)
            _collect_indices(outcome.in_flight_paths, in_flight)
            _collect_indices(outcome.unknown_paths, unknown)
            _collect_indices(outcome.failed_paths, failed)

        order_map = {idx: pos for pos, idx in enumerate(target_indices)}
        for bucket in (sent, already_sent, in_flight, failed, unknown):
            bucket.sort(key=lambda idx: order_map.get(idx, idx))

        remaining: list[int] = []
        for idx, artifact in enumerate(record.artifacts, 1):
            if (
                artifact.delivery == "pending"
                and artifact.path not in record.runtime.in_flight
                and entries[idx - 1]["available"]
            ):
                remaining.append(idx)

        return json_dumps(
            {
                "ok": True,
                "task_id": record.task_id,
                "sent": sent,
                "already_sent": already_sent,
                "in_flight": in_flight,
                "failed": failed,
                "unknown": unknown,
                "remaining": remaining,
            }
        )
