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

from ..adapters.generator import create_adapter
from ..generation.image_processor import GENERATED_IMAGE_EXTENSIONS
from ..shared.logging import safe_log_text
from ..shared.types import ImageCapability
from ..tasks.models import GenerationTaskRecord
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
                "/page/model",
                self.page_switch_model,
                ["POST"],
                "Switch the active image generation model from Page",
            ),
            (
                "/page/config",
                self.page_get_config,
                ["GET"],
                "Get full plugin configuration for Dashboard Page",
            ),
            (
                "/page/config/save",
                self.page_save_config,
                ["POST"],
                "Save and hot-apply plugin configuration from Dashboard Page",
            ),
            (
                "/page/providers/fetch-models",
                self.page_fetch_provider_models,
                ["POST"],
                "Fetch remote model list for an image provider from Dashboard Page",
            ),
            (
                "/page/session-models",
                self.page_update_session_models,
                ["POST"],
                "Manage per-session model bindings from Dashboard Page",
            ),
            (
                "/page/config/files/upload/<kind>",
                self.page_upload_config_file,
                ["POST"],
                "Upload preset/persona reference image from Dashboard Page",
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
                "/page/codex-oauth/start",
                self.page_codex_oauth_start,
                ["POST"],
                "Start standalone Codex OAuth PKCE authorization flow",
            ),
            (
                "/page/codex-oauth/complete",
                self.page_codex_oauth_complete,
                ["POST"],
                "Complete standalone Codex OAuth authorization from callback or auth.json",
            ),
            (
                "/page/codex-oauth/refresh",
                self.page_codex_oauth_refresh,
                ["POST"],
                "Force-refresh standalone Codex OAuth access token",
            ),
            (
                "/page/codex-oauth/disconnect",
                self.page_codex_oauth_disconnect,
                ["POST"],
                "Disconnect standalone Codex OAuth credentials for one profile",
            ),
        ]
        for route, handler, methods, description in page_routes:
            self.plugin.context.register_web_api(
                f"/{PLUGIN_NAME}{route}",
                handler,
                methods,
                description,
            )

    def _available_models(self) -> list[str]:
        """Return every selectable generation model in `provider/model` form.

        Returns:
            Model choices in the same format the Dashboard Page offers.
        """
        return self.plugin.config_manager.available_models

    def _model_capabilities(self) -> dict[str, dict[str, bool]]:
        """Return the adapter capabilities declared by each selectable model.

        Returns:
            A mapping of `provider/model` to the capability flags the Page uses
            to enable or disable the per-model form controls.
        """
        capabilities: dict[str, dict[str, bool]] = {}
        for provider in getattr(
            self.plugin.config_manager, "_all_provider_configs", []
        ):
            try:
                provider_capabilities = create_adapter(
                    provider, oauth_store=self.plugin.codex_oauth_store
                ).get_capabilities()
            except ValueError:
                # Unknown adapter types fail on submit; the Page falls back to
                # the capability flags of the active model in that case.
                continue
            flags = {
                "supports_image_to_image": bool(
                    provider_capabilities & ImageCapability.IMAGE_TO_IMAGE
                ),
                "supports_aspect_ratio": bool(
                    provider_capabilities & ImageCapability.ASPECT_RATIO
                ),
                "supports_resolution": bool(
                    provider_capabilities & ImageCapability.RESOLUTION
                ),
            }
            provider_name = provider.name.strip()
            for model in provider.available_models:
                model_key = f"{provider_name}/{model}" if provider_name else model
                capabilities[model_key] = flags
        return capabilities

    async def page_state(self):
        """Return plugin state used to initialize the Dashboard Page.

        Returns:
            A JSON response with model, template, capability, and runtime state.
        """
        plugin = self.plugin
        adapter_config = plugin.config_manager.adapter_config
        capabilities = (
            plugin.generator.adapter.get_capabilities()
            if plugin.generator and plugin.generator.adapter
            else ImageCapability.NONE
        )
        current_model = (
            f"{adapter_config.name}/{adapter_config.model}" if adapter_config else ""
        )
        return json_response(
            {
                "initialized": bool(plugin.generator and plugin.generator.adapter),
                "has_api_key": plugin.has_required_api_key(),
                "current_model": current_model,
                "available_models": self._available_models(),
                "model_capabilities": self._model_capabilities(),
                "default_image_count": plugin.config_manager.default_image_count,
                "max_image_count": plugin.config_manager.max_image_count,
                "default_aspect_ratio": plugin.config_manager.default_aspect_ratio,
                "default_resolution": plugin.config_manager.default_resolution,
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
                        "summary": safe_log_text(preset.prompt, 120),
                        "has_image": bool(preset.image),
                    }
                    for name, preset in plugin.config_manager.presets.items()
                ],
                "personas": [
                    {
                        "name": name,
                        "summary": safe_log_text(persona.prompt, 120),
                        "has_image": bool(persona.image),
                    }
                    for name, persona in plugin.config_manager.personas.items()
                ],
                "queue": {
                    "can_accept": plugin.task_manager.can_accept_generation_task(),
                    "max_running": plugin.config_manager.max_running_generation_tasks,
                    "max_queued": plugin.config_manager.max_queued_generation_tasks,
                },
                "history": {
                    "enabled": plugin.config_manager.enable_generation_task_history,
                    "limit": plugin.config_manager.generation_task_history_limit,
                    "retention_days": plugin.config_manager.generation_task_history_retention_days,
                    "resume_tasks_on_reload": plugin.config_manager.resume_tasks_on_reload,
                    "resume_task_max_age_minutes": plugin.config_manager.resume_task_max_age_minutes,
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
                self.plugin.config_manager.generation_task_history_limit,
                limit + offset,
                200,
            ),
        )
        records = self.plugin.task_manager.list_generation_tasks(
            include_finished=True,
            limit=scan_limit,
        )

        filtered: list[GenerationTaskRecord] = []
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
        target = (self.plugin.page_upload_dir / token).resolve()
        try:
            target.relative_to(self.plugin.page_upload_dir.resolve())
        except ValueError:
            return error_response("上传路径无效", status_code=400)
        self.plugin.page_upload_dir.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as output:
            output.write(data)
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
        image_count = plugin.normalize_image_count(payload.get("image_count"))
        aspect_ratio = str(
            payload.get("aspect_ratio") or plugin.config_manager.default_aspect_ratio
        ).strip()
        resolution = str(
            payload.get("resolution") or plugin.config_manager.default_resolution
        ).strip()
        model = str(payload.get("model") or "").strip()
        presets = payload.get("presets") or None
        personas = payload.get("personas") or None
        upload_tokens = payload.get("reference_tokens") or []
        reference_sources = [
            str(path)
            for token in upload_tokens
            if (path := self._uploaded_image_path(str(token)))
        ]
        if model and model not in self._available_models():
            return error_response(f"未知模型: {model}", status_code=400)

        # Page generation runs from Dashboard auth context. Prefer the signed-in
        # WebUI username so overview statistics can attribute tasks correctly.
        webui_username = str(getattr(request, "username", None) or "").strip()
        page_user_origin = (
            f"webui:{webui_username}" if webui_username else "webui:admin"
        )

        result = await plugin.public_api.submit_generation_task(
            prompt=prompt,
            source="Page",
            unified_msg_origin=page_user_origin,
            image_count=image_count,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            reference_image_sources=reference_sources,
            presets=presets,
            personas=personas,
            is_admin=True,
            model=model or None,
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

    async def page_switch_model(self):
        """Switch the active generation model from the Dashboard Page.

        Persists the chosen model and reloads the runtime helpers so later
        requests use it, without submitting a generation task.

        Returns:
            A JSON response with the model now in use, or an error response.
        """
        plugin = self.plugin
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return error_response("请求体必须是 JSON 对象", status_code=400)
        model = str(payload.get("model") or "").strip()
        if not model:
            return error_response("缺少 model 参数", status_code=400)

        adapter_config = plugin.config_manager.adapter_config
        if model not in self._available_models():
            return error_response(f"未知模型: {model}", status_code=400)

        current_model = (
            f"{adapter_config.name}/{adapter_config.model}" if adapter_config else ""
        )
        if model != current_model:
            await plugin.switch_generation_model(model)
        return json_response(
            {
                "current_model": model,
                "switched": model != current_model,
            }
        )
