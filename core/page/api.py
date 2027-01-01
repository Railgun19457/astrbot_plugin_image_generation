"""Backend API handlers for the plugin Dashboard Page."""

from __future__ import annotations

import asyncio
import base64
import hashlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from astrbot.api.web import (
    PluginUploadFile,
    error_response,
    file_response,
    json_response,
    request,
)

from ..api.submission import submit_image_generation
from ..generation.image_processor import GENERATED_IMAGE_EXTENSIONS, ensure_image_dir
from ..shared.logging import safe_log_text
from ..shared.nai_artist_store import CatalogConflict
from ..shared.types import ImageCapability
from ..tasks.models import GenerationTask
from .config_api import PageConfigMixin
from .payload import PagePayloadMixin
from .stats import PageStatsMixin

PLUGIN_NAME = "astrbot_plugin_image_generation"
PAGE_PREVIEW_MAX_BYTES = 12 * 1024 * 1024


class ImageGenerationPageAPI(PageConfigMixin, PagePayloadMixin, PageStatsMixin):
    """Register and serve backend endpoints used by the Dashboard Page."""

    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin

    def register(self) -> None:
        """Register backend APIs used by the plugin Dashboard Page."""
        page_routes = [
            ("/page/state", self.page_state, ["GET"], "Image generation Page state"),
            (
                "/page/nai/artist-catalog",
                self.page_get_nai_artist_catalog,
                ["GET"],
                "Get optional NovelAI artist catalog",
            ),
            (
                "/page/nai/artist-catalog/save",
                self.page_save_nai_artist_catalog,
                ["POST"],
                "Save optional NovelAI artist catalog",
            ),
            (
                "/page/stats",
                self.page_stats,
                ["GET"],
                "Image generation Page statistics",
            ),
            ("/page/tasks", self.page_tasks, ["GET"], "Image generation Page tasks"),
            (
                "/page/tasks/<task_id>",
                self.page_task_detail,
                ["GET"],
                "Image generation Page task detail",
            ),
            (
                "/page/tasks/<task_id>/cancel",
                self.page_cancel_task,
                ["POST"],
                "Cancel image generation Page task",
            ),
            (
                "/page/tasks/<task_id>/images/<image_index>/download",
                self.page_download_task_image,
                ["GET"],
                "Download generated image from Page",
            ),
            (
                "/page/tasks/<task_id>/images/<image_index>/preview",
                self.page_preview_task_image,
                ["GET"],
                "Preview generated image from Page",
            ),
            (
                "/page/gallery",
                self.page_gallery,
                ["GET"],
                "Image generation Page gallery",
            ),
            (
                "/page/reference/upload",
                self.page_upload_reference,
                ["POST"],
                "Upload reference image from Page",
            ),
            (
                "/page/generate",
                self.page_generate,
                ["POST"],
                "Submit image generation task from Page",
            ),
            (
                "/page/config",
                self.page_get_config,
                ["GET"],
                "Get full plugin configuration for Dashboard Page",
            ),
            (
                "/page/config/reveal-keys",
                self.page_reveal_keys,
                ["POST"],
                "Reveal selected saved keys in the provider editor",
            ),
            (
                "/page/config/save",
                self.page_save_config,
                ["POST"],
                "Save and hot-apply plugin configuration from Dashboard Page",
            ),
            (
                "/page/models/catalog",
                self.page_model_catalog,
                ["POST"],
                "Resolve draft channel capabilities without contacting providers",
            ),
            (
                "/page/routing/preview",
                self.page_preview_route,
                ["POST"],
                "Preview draft model routing",
            ),
            (
                "/page/providers/fetch-models",
                self.page_fetch_provider_models,
                ["POST"],
                "Fetch remote model list for an image provider from Dashboard Page",
            ),
            (
                "/page/sessions/reset-usage",
                self.page_reset_session_usage,
                ["POST"],
                "Reset usage and cooldown for selected sessions",
            ),
            (
                "/page/config/files/upload/<kind>",
                self.page_upload_config_file,
                ["POST"],
                "Upload config asset (reference image or ComfyUI workflow JSON) from Dashboard Page",
            ),
            (
                "/page/config/files/preview",
                self.page_preview_config_file,
                ["GET"],
                "Preview stored preset/persona reference image from Dashboard Page",
            ),
            (
                "/page/codex-oauth/status",
                self.page_codex_oauth_status,
                ["GET"],
                "Get standalone Codex OAuth authorization status",
            ),
            (
                "/page/codex-oauth/<action>",
                self.page_codex_oauth_action,
                ["POST"],
                "Manage one Codex OAuth supplier authorization",
            ),
        ]
        for route, handler, methods, description in page_routes:
            self.plugin.context.register_web_api(
                f"/{PLUGIN_NAME}{route}",
                handler,
                methods,
                description,
            )

    async def page_get_nai_artist_catalog(self):
        """Return the optional catalog via the authenticated Dashboard bridge."""
        try:
            return json_response(self.plugin.artist_catalog.read())
        except (ValueError, OSError):
            return error_response("NAI 画师库读取失败，请检查本地数据文件", status_code=500)

    async def page_save_nai_artist_catalog(self):
        """Validate and atomically replace the catalog, preserving revisions."""
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return error_response("请求体必须是 JSON 对象", status_code=400)
        try:
            result = self.plugin.artist_catalog.save(
                payload.get("revision"), payload.get("tags")
            )
        except CatalogConflict as exc:
            return error_response(str(exc), status_code=409)
        except ValueError as exc:
            return error_response(str(exc), status_code=400)
        except OSError:
            return error_response("NAI 画师库保存失败，原数据未被覆盖", status_code=500)
        return json_response(result)

    async def page_state(self):
        """Return plugin state used to initialize the Dashboard Page.

        Returns:
            A JSON response with model, template, capability, and runtime state.
        """
        plugin = self.plugin
        capabilities = (
            plugin.generator.adapter.get_capabilities()
            if plugin.generator and plugin.generator.adapter
            else ImageCapability.NONE
        )
        from ..routing.options import request_options

        current_model = (
            plugin.config_manager.default_choice
            or plugin.router.resolve_session_model()[0]
        )
        return json_response(
            {
                "initialized": bool(plugin.generator and plugin.generator.adapter),
                "has_api_key": plugin.router.has_required_api_key(),
                "current_model": current_model,
                "available_models": plugin.config_manager.choices,
                "routes": plugin.config_manager.route_options,
                "model_names": {
                    k: r["display_name"]
                    for k, r in plugin.config_manager.catalog.items()
                },
                "request_options": request_options(plugin.config_manager),
                "model_channels": {
                    key: row["logical_id"]
                    for key, row in plugin.config_manager.catalog.items()
                    if row["enabled"]
                },
                "default_image_count": plugin.config_manager.generation.default_image_count,
                "max_image_count": plugin.config_manager.generation.max_image_count,
                "default_aspect_ratio": plugin.config_manager.generation.default_aspect_ratio,
                "default_resolution": plugin.config_manager.generation.default_resolution,
                "supports_image_to_image": bool(
                    capabilities & ImageCapability.IMAGE_TO_IMAGE
                ),
                "supports_aspect_ratio": bool(
                    capabilities & ImageCapability.ASPECT_RATIO
                ),
                "supports_resolution": bool(capabilities & ImageCapability.RESOLUTION),
                "presets": [
                    {
                        "name": name,
                        "model": preset.model,
                        "summary": safe_log_text(preset.prompt, 120),
                        "has_image": bool(preset.image),
                    }
                    for name, preset in plugin.config_manager.presets.items()
                ],
                "personas": [
                    {
                        "name": name,
                        "model": persona.model,
                        "summary": safe_log_text(persona.prompt, 120),
                        "has_image": bool(persona.image),
                    }
                    for name, persona in plugin.config_manager.personas.items()
                ],
                "queue": {
                    "can_accept": plugin.task_manager.can_accept_generation_task(),
                    "max_running": plugin.config_manager.generation.max_running_generation_tasks,
                    "max_queued": plugin.config_manager.generation.max_queued_generation_tasks,
                },
                "history": {
                    "enabled": plugin.config_manager.generation.enable_generation_task_history,
                    "limit": plugin.config_manager.generation.generation_task_history_limit,
                    "retention_days": plugin.config_manager.generation.generation_task_history_retention_days,
                    "resume_tasks_on_reload": plugin.config_manager.generation.resume_tasks_on_reload,
                    "resume_task_max_age_minutes": plugin.config_manager.generation.resume_task_max_age_minutes,
                },
                "session_model_count": len(plugin.session_model_store.all()),
            }
        )

    async def page_stats(self):
        """Return aggregated dashboard statistics for the overview page.

        Returns:
            A JSON response with summary cards and chart-ready distributions.
        """
        days_raw = str(request.query.get("days", "7") or "7").strip()
        try:
            days = max(0, int(days_raw))
        except ValueError:
            return error_response("days 必须是非负整数", status_code=400)
        return json_response(self._page_stats_payload(days=days))

    async def page_tasks(self):
        """Return generation tasks for the Dashboard Page.

        Returns:
            A JSON response containing filtered and paginated task summaries.
        """
        status_filter = str(request.query.get("status", "all") or "all").strip()
        source_filter = str(request.query.get("source", "") or "").strip().lower()
        model_filter = str(request.query.get("model", "") or "").strip().lower()
        keyword = str(request.query.get("keyword", "") or "").strip().lower()
        days_raw = str(request.query.get("days", "0") or "0").strip()
        try:
            days = max(0, int(days_raw))
        except ValueError:
            return error_response("days 必须是非负整数", status_code=400)
        limit = max(1, min(request.query.get("limit", 30, type=int), 200))
        offset = max(0, request.query.get("offset", 0, type=int))
        since = self._parse_page_datetime(request.query.get("since"))
        until = self._parse_page_datetime(request.query.get("until"))
        if days > 0 and since is None:
            since = datetime.now() - timedelta(days=days)

        # Scan full local history so the queue can page through all saved tasks.
        scan_limit = min(
            5000,
            max(
                self.plugin.config_manager.generation.generation_task_history_limit,
                limit + offset,
                200,
            ),
        )
        records = self.plugin.task_manager.list_generation_tasks(
            include_finished=True,
            limit=scan_limit,
        )

        filtered: list[GenerationTask] = []
        model_names: set[str] = set()
        source_names: set[str] = set()
        for record in records:
            record_model = str(record.model or "").strip()
            record_source = str(record.source or "").strip()
            if record_model:
                model_names.add(record_model)
            if record_source:
                source_names.add(record_source)

            if status_filter == "active":
                if not record.is_active:
                    continue
            elif status_filter not in {"", "all"} and (
                record.status.value != status_filter
            ):
                continue

            if source_filter and source_filter not in record_source.lower():
                continue
            if model_filter and model_filter not in record_model.lower():
                continue

            record_time = record.finished_at or record.started_at or record.created_at
            if since and record_time and record_time < since:
                continue
            if until and record_time and record_time > until:
                continue

            if keyword:
                haystack = " ".join(
                    [
                        record.task_id,
                        record.prompt_summary or "",
                        record.prompt or "",
                        record.preset or "",
                        record.preset_label or "",
                        record.source or "",
                        record.model or "",
                        record.status.value,
                        record.unified_msg_origin or "",
                        record.message or "",
                        record.error or "",
                    ]
                ).lower()
                if keyword not in haystack:
                    continue
            filtered.append(record)

        total = len(filtered)
        page_records = filtered[offset : offset + limit]
        return json_response(
            {
                "tasks": [self._page_task_payload(record) for record in page_records],
                "total": total,
                "offset": offset,
                "limit": limit,
                "models": sorted(model_names),
                "sources": sorted(source_names),
            }
        )

    async def page_task_detail(self, task_id: str):
        """Return one generation task detail for the Dashboard Page.

        Args:
            task_id: Generation task ID from the route.

        Returns:
            A JSON response with task detail or an error response.
        """
        normalized_task_id = str(task_id or "").strip()
        record = self.plugin.task_manager.get_generation_task(normalized_task_id)
        if not record:
            return error_response(f"任务不存在: {normalized_task_id}", status_code=404)
        return json_response(
            {"task": self._page_task_payload(record, include_detail=True)}
        )

    async def page_cancel_task(self, task_id: str):
        """Cancel an active generation task from the Dashboard Page.

        Args:
            task_id: Generation task ID from the route.

        Returns:
            A JSON response with operation status.
        """
        normalized_task_id = str(task_id or "").strip()
        ok, message = self.plugin.task_manager.cancel_generation_task(
            normalized_task_id
        )
        status_code = 200 if ok else 400
        return json_response(
            {"ok": ok, "message": message, "task_id": normalized_task_id},
            status_code=status_code,
        )

    async def page_download_task_image(self, task_id: str, image_index: str):
        """Download one generated image file through a safe Page endpoint.

        Args:
            task_id: Generation task ID from the route.
            image_index: 1-based image index in the task result list.

        Returns:
            A file response or an error response.
        """
        normalized_task_id = str(task_id or "").strip()
        record = self.plugin.task_manager.get_generation_task(normalized_task_id)
        if not record:
            return error_response(f"任务不存在: {normalized_task_id}", status_code=404)
        path = self._result_image_path(record, image_index)
        if not path:
            return error_response("图片不存在或不可访问", status_code=404)
        return file_response(path, filename=path.name)

    async def page_preview_task_image(self, task_id: str, image_index: str):
        """Return a small inline preview payload for one generated image.

        Args:
            task_id: Generation task ID from the route.
            image_index: 1-based image index in the task result list.

        Returns:
            A JSON response with a data URL preview, or an error response.
        """
        normalized_task_id = str(task_id or "").strip()
        record = self.plugin.task_manager.get_generation_task(normalized_task_id)
        if not record:
            return error_response(f"任务不存在: {normalized_task_id}", status_code=404)
        path = self._result_image_path(record, image_index)
        if not path:
            return error_response("图片不存在或不可访问", status_code=404)
        size = path.stat().st_size
        if size > PAGE_PREVIEW_MAX_BYTES:
            return error_response(
                "图片过大，请改用下载查看",
                status_code=413,
                data={
                    "download_endpoint": (
                        f"page/tasks/{normalized_task_id}/images/{image_index}/download"
                    ),
                    "size": size,
                },
            )
        mime_type = self._page_image_mime_type(path)
        data = path.read_bytes()
        return json_response(
            {
                "task_id": normalized_task_id,
                "image_index": int(str(image_index).strip()),
                "filename": path.name,
                "mime_type": mime_type,
                "size": size,
                "data_url": (
                    f"data:{mime_type};base64,{base64.b64encode(data).decode('ascii')}"
                ),
            }
        )

    async def page_gallery(self):
        """Return generated image gallery items from task history.

        Returns:
            A JSON response containing filtered gallery image entries.
        """
        status_filter = str(request.query.get("status", "all") or "all").strip()
        model_filter = str(request.query.get("model", "") or "").strip().lower()
        keyword = str(request.query.get("keyword", "") or "").strip().lower()
        days_raw = str(request.query.get("days", "0") or "0").strip()
        try:
            days = max(0, int(days_raw))
        except ValueError:
            return error_response("days 必须是非负整数", status_code=400)
        limit = max(1, min(request.query.get("limit", 60, type=int), 200))
        offset = max(0, request.query.get("offset", 0, type=int))
        available_only = str(
            request.query.get("available_only", "") or ""
        ).strip().lower() not in {"", "0", "false", "no"}
        since = self._parse_page_datetime(request.query.get("since"))
        until = self._parse_page_datetime(request.query.get("until"))
        if days > 0 and since is None:
            since = datetime.now() - timedelta(days=days)

        # Scan more task records than page size because one task can yield
        # multiple gallery images.
        scan_limit = min(1000, max((limit + offset) * 5, 200))
        records = self.plugin.task_manager.list_generation_tasks(
            include_finished=True,
            limit=scan_limit,
        )
        items: list[dict[str, Any]] = []
        model_names: set[str] = set()
        for record in records:
            record_model = str(record.model or "").strip()
            if record_model:
                model_names.add(record_model)
            if (
                status_filter not in {"", "all"}
                and record.status.value != status_filter
            ):
                continue
            if model_filter and model_filter not in record_model.lower():
                continue
            record_time = record.finished_at or record.started_at or record.created_at
            if since and record_time and record_time < since:
                continue
            if until and record_time and record_time > until:
                continue
            if keyword:
                haystack = " ".join(
                    [
                        record.task_id,
                        record.prompt_summary or "",
                        record.preset or "",
                        record.source or "",
                        record.model or "",
                        record.status.value,
                    ]
                ).lower()
                if keyword not in haystack:
                    continue
            items.extend(self._gallery_items_for_record(record))

        hidden_count = 0
        if available_only:
            hidden_count = sum(1 for item in items if not item.get("available"))
            items = [item for item in items if item.get("available")]

        total = len(items)
        page_items = items[offset : offset + limit]
        return json_response(
            {
                "items": page_items,
                "total": total,
                "offset": offset,
                "limit": limit,
                "available_count": sum(1 for item in items if item.get("available")),
                "hidden_count": hidden_count,
                "models": sorted(model_names),
            }
        )

    async def page_upload_reference(self):
        """Upload and validate one reference image for Page generation.

        Returns:
            A JSON response containing an opaque upload token.
        """
        files = await request.files()
        upload = files.get("file")
        if not isinstance(upload, PluginUploadFile):
            return error_response("缺少上传文件", status_code=400)
        data = await upload.read()
        max_bytes = (
            self.plugin.config_manager.usage_settings.max_image_size_mb * 1024 * 1024
        )
        if not data:
            return error_response("上传文件为空", status_code=400)
        if len(data) > max_bytes:
            return error_response(
                f"参考图超过大小限制 ({self.plugin.config_manager.usage_settings.max_image_size_mb}MB)",
                status_code=400,
            )
        image_data = self.plugin.image_processor.validate_image_data(
            data,
            log_source=upload.filename or "Page upload",
        )
        if not image_data:
            return error_response("上传文件不是受支持的图片", status_code=400)
        suffix = GENERATED_IMAGE_EXTENSIONS.get(image_data.mime_type, ".png")
        digest = hashlib.md5(data).hexdigest()[:12]
        token = (
            f"upload_{int(asyncio.get_running_loop().time() * 1000)}_{digest}{suffix}"
        )
        upload_dir = ensure_image_dir(self.plugin.page_upload_dir).resolve()
        target = (upload_dir / token).resolve()
        try:
            target.relative_to(upload_dir)
        except ValueError:
            return error_response("上传路径无效", status_code=400)
        target.write_bytes(data)
        return json_response(
            {
                "token": token,
                "filename": Path(upload.filename or token).name,
                "mime_type": image_data.mime_type,
                "size": len(data),
            }
        )

    async def page_generate(self):
        """Submit one image generation task from the Dashboard Page.

        Returns:
            A JSON response with submitted task information.
        """
        plugin = self.plugin
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return error_response("请求体必须是 JSON 对象", status_code=400)
        prompt = str(payload.get("prompt") or "").strip()
        image_count = plugin.config_manager.normalize_image_count(
            payload.get("image_count")
        )
        aspect_ratio = str(payload.get("aspect_ratio") or "").strip() or None
        resolution = str(payload.get("resolution") or "").strip() or None
        model = str(payload.get("model") or "").strip()
        presets = payload.get("presets") or None
        personas = payload.get("personas") or None
        upload_tokens = payload.get("reference_tokens") or []
        reference_sources = [
            str(path)
            for token in upload_tokens
            if (path := self._uploaded_image_path(str(token)))
        ]
        # Page generation runs from Dashboard auth context. Prefer the signed-in
        # WebUI username so overview statistics can attribute tasks correctly.
        webui_username = str(getattr(request, "username", None) or "").strip()
        page_user_origin = (
            f"webui:{webui_username}" if webui_username else "webui:admin"
        )

        result = await submit_image_generation(
            plugin,
            prompt=prompt,
            pixels=payload.get("pixels", ""),
            strict_edit=payload.get("strict_edit") is True,
            negative_prompt=payload.get("negative_prompt"),
            parameters=payload.get("parameters", {}),
            gif_requested=payload.get("gif") is True,
            source="Page",
            sender_id=webui_username or "admin",
            caller_type="user",
            unified_msg_origin=page_user_origin,
            image_count=image_count,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            reference_image_sources=reference_sources,
            presets=presets,
            personas=personas,
            is_admin=True,
            requested_model=model,
        )
        if not result.ok:
            return error_response(
                result.message,
                status_code=400,
                data={"code": result.code, "error": result.error},
            )
        record = plugin.task_manager.get_generation_task(result.task_id or "")
        return json_response(
            {
                "ok": True,
                "message": result.message,
                "task_id": result.task_id,
                "task": self._page_task_payload(record) if record else None,
            }
        )
