"""Backend config & per-session model endpoints for the Dashboard Page."""

from __future__ import annotations

import base64
import hashlib
import re
from contextlib import suppress
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.web import PluginUploadFile, error_response, json_response, request

from ..config.store import load_provider_templates
from ..generation.image_processor import GENERATED_IMAGE_EXTENSIONS
from ..oauth.codex_oauth import validate_provider_id
from ..shared.logging import log_prefix, safe_log_text
from .model_fetcher import fetch_provider_models

LOG = log_prefix("PageConfig")
CONFIG_PREVIEW_MAX_BYTES = 12 * 1024 * 1024
CONFIG_UPLOAD_FOLDERS: dict[str, str] = {
    "preset": "prompt_templates/preset_templates/preset_image",
    "persona": "prompt_templates/personas/persona_image",
}


def _sanitize_upload_filename(raw_name: str, fallback_ext: str) -> str:
    """Produce a safe filesystem filename preserving valid extensions."""
    name = Path(str(raw_name or "")).name.strip()
    stem = Path(name).stem if name else ""
    ext = Path(name).suffix.lower() if name else ""
    safe_stem = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", stem).strip("_")
    if not safe_stem:
        safe_stem = "ref"
    if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        ext = fallback_ext
    return f"{safe_stem[:48]}{ext}"


def _parse_umo_parts(umo: str) -> dict[str, str]:
    """Parse platform, message type, and session ID from one UMO string."""
    parts = umo.split(":")
    return {
        "platform": parts[0] if len(parts) >= 1 and parts[0] else "unknown",
        "message_type": parts[1] if len(parts) >= 2 and parts[1] else "unknown",
        "session_id": ":".join(parts[2:]) if len(parts) >= 3 else umo,
    }


class PageConfigMixin:
    """Provide Dashboard Page endpoints for plugin config and session models."""

    def _raw_plugin_config(self) -> dict[str, Any]:
        """Return a JSON-safe deep copy of the current plugin configuration."""
        return self.plugin.config_manager.export_full_config()

    def _plugin_config_schema(self) -> dict[str, Any]:
        """Return provider template metadata used by the Dashboard Page editor."""
        return {
            "api_providers": {
                "templates": load_provider_templates(),
            }
        }

    def _list_chat_providers(self) -> list[dict[str, str]]:
        """Return AstrBot LLM chat providers selectable by safety audit settings."""
        providers: list[dict[str, str]] = []
        getter = getattr(self.plugin.context, "get_all_providers", None)
        if not callable(getter):
            return providers
        with suppress(Exception):
            for provider in getter() or []:
                meta = provider.meta() if hasattr(provider, "meta") else None
                provider_id = str(getattr(meta, "id", "") or "").strip()
                if not provider_id:
                    continue
                model_name = str(
                    getattr(meta, "model", "")
                    or (provider.get_model() if hasattr(provider, "get_model") else "")
                    or ""
                ).strip()
                provider_type = str(getattr(meta, "type", "") or "").strip()
                label = (
                    f"{provider_id} ({model_name})"
                    if model_name and model_name not in provider_id
                    else provider_id
                )
                providers.append(
                    {
                        "id": provider_id,
                        "label": label,
                        "model": model_name,
                        "type": provider_type,
                    }
                )
        return providers

    async def _collect_known_sessions(self) -> list[dict[str, Any]]:
        """Aggregate known sessions from AstrBot DB, task history, and bindings."""
        known_order: list[str] = []
        known_set: set[str] = set()
        alias_names: dict[str, str] = {}

        def _remember(raw_umo: Any) -> None:
            umo = str(raw_umo or "").strip()
            if not umo or umo.startswith("webui:"):
                return
            if umo not in known_set:
                known_set.add(umo)
                known_order.append(umo)

        # 1. Query AstrBot DB for known conversations, aliases, and senders.
        db_getter = getattr(self.plugin.context, "get_db", None)
        db_helper = db_getter() if callable(db_getter) else None
        if db_helper is not None:
            with suppress(Exception):
                from astrbot.core.db.po import ConversationV3, UmoAlias, UmoSender
                from sqlmodel import col, func, select

                sources = (
                    select(
                        col(ConversationV3.umo).label("umo"),
                        col(ConversationV3.updated_at).label("updated_at"),
                    )
                    .union_all(
                        select(UmoSender.umo, UmoSender.updated_at),
                        select(UmoAlias.umo, UmoAlias.updated_at),
                    )
                    .subquery()
                )
                async with db_helper.get_db() as session:
                    result = await session.execute(
                        select(sources.c.umo)
                        .where(sources.c.umo.is_not(None), sources.c.umo != "")
                        .group_by(sources.c.umo)
                        .order_by(
                            func.max(sources.c.updated_at).desc(), sources.c.umo.asc()
                        )
                        .limit(500)
                    )
                    for row in result.fetchall():
                        _remember(row[0])

        # 2. Merge UMOs from session model bindings, task history, usage, and lists.
        session_models = self.plugin.session_model_store.all()
        for umo in session_models:
            _remember(umo)
        task_counts: dict[str, int] = {}
        image_counts: dict[str, int] = {}
        for record in self.plugin.task_manager.list_generation_tasks(
            include_finished=True,
            limit=500,
        ):
            umo = str(record.unified_msg_origin or "").strip()
            _remember(umo)
            if umo:
                task_counts[umo] = task_counts.get(umo, 0) + 1
                image_counts[umo] = image_counts.get(umo, 0) + int(
                    record.result_count or 0
                )
        for umo in self.plugin.usage_manager.list_today_active_scopes():
            _remember(umo)
        usage_settings = self.plugin.config_manager.usage_settings
        safety_settings = self.plugin.config_manager.safety_audit_settings
        blacklist_set = set(usage_settings.umo_blacklist)
        whitelist_set = set(usage_settings.umo_whitelist)
        safety_whitelist_set = set(safety_settings.umo_whitelist)
        for umo in usage_settings.umo_blacklist:
            _remember(umo)
        for umo in usage_settings.umo_whitelist:
            _remember(umo)
        for umo in safety_settings.umo_whitelist:
            _remember(umo)

        # 3. Resolve friendly display names via AstrBot UmoAlias table.
        if (
            db_helper is not None
            and known_order
            and hasattr(db_helper, "get_umo_aliases")
        ):
            with suppress(Exception):
                aliases = await db_helper.get_umo_aliases(known_order)
                for alias in aliases or []:
                    umo = str(getattr(alias, "umo", "") or "").strip()
                    user_alias = str(getattr(alias, "user_alias", "") or "").strip()
                    auto_name = str(getattr(alias, "auto_name", "") or "").strip()
                    name = user_alias or auto_name
                    if umo and name:
                        alias_names[umo] = name

        available_models = set(self.plugin.config_manager.choices)
        global_model = self.plugin.router.resolve_session_model()[0]

        sessions: list[dict[str, Any]] = []
        for umo in known_order:
            parts = _parse_umo_parts(umo)
            bound_model = session_models.get(umo, "")
            is_override = bool(bound_model)
            is_override_valid = bool(bound_model and bound_model in available_models)
            effective_model = bound_model if is_override_valid else global_model
            usage_info = self.plugin.usage_manager.get_session_today_usage(umo)
            sessions.append(
                {
                    "umo": umo,
                    "display_name": alias_names.get(umo) or parts["session_id"] or umo,
                    "platform": parts["platform"],
                    "message_type": parts["message_type"],
                    "session_id": parts["session_id"],
                    "session_model": bound_model,
                    "effective_model": effective_model,
                    "is_override": is_override,
                    "is_override_valid": is_override_valid,
                    "is_blacklisted": umo in blacklist_set,
                    "is_whitelisted": umo in whitelist_set,
                    "is_safety_whitelisted": umo in safety_whitelist_set,
                    "today_used": usage_info["used"],
                    "today_reserved": usage_info["reserved"],
                    "daily_limit": usage_info["limit"],
                    "daily_limit_enabled": usage_info["limit_enabled"],
                    "total_tasks": task_counts.get(umo, 0),
                    "total_images": image_counts.get(umo, 0),
                }
            )

        # Show sessions with explicit rules (model override or access list) first.
        sessions.sort(
            key=lambda item: (
                0
                if (
                    item["is_override"]
                    or item["is_blacklisted"]
                    or item["is_whitelisted"]
                )
                else 1,
                -item["today_used"],
            )
        )
        return sessions

    async def _build_config_payload(self) -> dict[str, Any]:
        """Build the unified response payload for `GET/POST /page/config`."""
        current_model = self.plugin.router.resolve_session_model()[0]
        return {
            "config": self._raw_plugin_config(),
            "schema": self._plugin_config_schema(),
            "current_model": current_model,
            "available_models": self.plugin.config_manager.choices,
            "model_capabilities": self._model_capabilities(),
            "session_models": self.plugin.session_model_store.all(),
            "known_sessions": await self._collect_known_sessions(),
            "chat_providers": self._list_chat_providers(),
        }

    async def page_get_config(self):
        """Return full plugin configuration, schema, sessions, and providers."""
        return json_response(await self._build_config_payload())

    async def page_save_config(self):
        """Validate, save, and hot-apply plugin configuration from Page."""
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return error_response("请求体必须是 JSON 对象", status_code=400)
        incoming = payload.get("config", payload)
        if not isinstance(incoming, dict):
            return error_response("配置对象格式无效", status_code=400)

        try:
            from ..config.changes import ConfigConflict, save_changes

            save_changes(
                self.plugin.config_manager,
                self.plugin.session_model_store,
                payload.get("base"),
                incoming,
                payload.get("provider_renames"),
                payload.get("model_renames"),
                payload.get("session_models"),
            )
            await self.plugin.apply_config_update()
        except ConfigConflict as exc:
            if payload.get("resolve_conflicts") is True:
                return json_response(
                    {"conflict": True, "config": self._raw_plugin_config()}
                )
            return error_response(str(exc), status_code=400)
        except ValueError as exc:
            return error_response(f"请检查配置: {exc}", status_code=400)
        except Exception as exc:
            logger.exception(f"{LOG} Page 保存配置失败")
            return error_response(f"保存配置失败: {exc}", status_code=500)

        result = await self._build_config_payload()
        result["ok"] = True
        return json_response(result)

    async def page_preview_route(self):
        from ..routing.preview import preview

        body = await request.json(default={})
        try:
            catalog = self.plugin.config_manager.draft_catalog(
                body["providers"], body.get("models")
            )
            if body.get("compare"):
                # Return only the effective, non-credential fields for this model.
                fields = (
                    "enabled",
                    "text_to_image",
                    "references",
                    "edit",
                    "gif",
                    "sizes",
                    "min_refs",
                    "aspect_ratios",
                    "resolutions",
                    "max_refs",
                    "priority",
                    "capability_sources",
                )
                return json_response(
                    {
                        "channels": [
                            {"model": key, **{k: p[k] for k in fields}}
                            for key, p in catalog.items()
                            if p["logical_id"].casefold() == body["compare"].casefold()
                        ]
                    }
                )
            return json_response(
                {
                    "rows": preview(
                        catalog,
                        body["query"],
                        body["routing"],
                        self.plugin.config_manager.parse_model_routing_settings(
                            body["routing"]
                        ),
                    )
                }
            )
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            return error_response(f"试算参数无效: {exc}", status_code=400)

    async def page_fetch_provider_models(self):
        """Fetch remote selectable models for a draft or saved provider config."""
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return error_response("请求体必须是 JSON 对象", status_code=400)
        provider = payload.get("provider", payload)
        if not isinstance(provider, dict):
            return error_response("供应商配置格式无效", status_code=400)
        try:
            result = await fetch_provider_models(
                provider,
                oauth_store=self.plugin.codex_oauth_store,
            )
        except ValueError as exc:
            return error_response(str(exc), status_code=400)
        except Exception as exc:
            logger.warning(
                f"{LOG} 拉取远程模型失败: {safe_log_text(exc, 200)}",
                exc_info=True,
            )
            return error_response(f"拉取远程模型失败: {exc}", status_code=500)
        return json_response({"ok": True, **result})

    async def page_update_session_models(self):
        """Manage per-session model bindings, access lists, and daily usage."""
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return error_response("请求体必须是 JSON 对象", status_code=400)

        action = str(payload.get("action") or "set").strip().lower()
        available_models = set(self.plugin.config_manager.choices)
        config_mutated = False

        if action == "set":
            umo = str(payload.get("umo") or "").strip()
            model = str(payload.get("model") or "").strip()
            if not umo:
                return error_response("缺少会话 UMO", status_code=400)
            if model and model not in available_models:
                return error_response(f"未知模型: {model}", status_code=400)
            if model:
                self.plugin.session_model_store.set(umo, model)
            else:
                self.plugin.session_model_store.delete(umo)
        elif action == "delete":
            umo = str(payload.get("umo") or "").strip()
            if not umo:
                return error_response("缺少会话 UMO", status_code=400)
            self.plugin.session_model_store.delete(umo)
        elif action == "clear_invalid":
            self.plugin.session_model_store.clear_invalid(available_models)
        elif action == "reset_all":
            self.plugin.session_model_store.replace_all({})
        elif action == "replace":
            sessions = payload.get("sessions")
            if not isinstance(sessions, dict):
                return error_response("sessions 必须是对象", status_code=400)
            invalid = [
                str(model)
                for model in sessions.values()
                if str(model or "").strip()
                and str(model or "").strip() not in available_models
            ]
            if invalid:
                return error_response(
                    f"包含未知模型: {', '.join(invalid[:3])}",
                    status_code=400,
                )
            self.plugin.session_model_store.replace_all(sessions)
        elif action == "batch_set_model":
            raw_umos = payload.get("umos")
            umos = [
                str(u or "").strip()
                for u in (raw_umos if isinstance(raw_umos, list) else [])
                if str(u or "").strip()
            ]
            if not umos:
                return error_response("请至少选择一个会话", status_code=400)
            model = str(payload.get("model") or "").strip()
            if model and model not in available_models:
                return error_response(f"未知模型: {model}", status_code=400)
            for umo in dict.fromkeys(umos):
                if model:
                    self.plugin.session_model_store.set(umo, model)
                else:
                    self.plugin.session_model_store.delete(umo)
        elif action == "batch_access":
            raw_umos = payload.get("umos")
            umos = list(
                dict.fromkeys(
                    str(u or "").strip()
                    for u in (raw_umos if isinstance(raw_umos, list) else [])
                    if str(u or "").strip()
                )
            )
            if not umos:
                return error_response("请至少选择一个会话", status_code=400)
            mode = str(payload.get("mode") or "").strip().lower()
            full_cfg = self.plugin.config_manager.export_full_config()
            limits = full_cfg.setdefault("user_limits", {})
            safety = full_cfg.setdefault("safety_audit", {})
            blacklist = list(limits.get("umo_blacklist") or [])
            whitelist = list(limits.get("umo_whitelist") or [])
            safety_wl = list(safety.get("umo_whitelist") or [])
            target_set = set(umos)

            if mode == "blacklist":
                whitelist = [u for u in whitelist if u not in target_set]
                for umo in umos:
                    if umo not in blacklist:
                        blacklist.append(umo)
                limits["umo_blacklist"] = blacklist
                limits["umo_whitelist"] = whitelist
            elif mode == "whitelist":
                blacklist = [u for u in blacklist if u not in target_set]
                for umo in umos:
                    if umo not in whitelist:
                        whitelist.append(umo)
                limits["umo_blacklist"] = blacklist
                limits["umo_whitelist"] = whitelist
            elif mode == "normal":
                limits["umo_blacklist"] = [u for u in blacklist if u not in target_set]
                limits["umo_whitelist"] = [u for u in whitelist if u not in target_set]
            elif mode == "safety_whitelist_add":
                for umo in umos:
                    if umo not in safety_wl:
                        safety_wl.append(umo)
                safety["umo_whitelist"] = safety_wl
            elif mode == "safety_whitelist_remove":
                safety["umo_whitelist"] = [u for u in safety_wl if u not in target_set]
            else:
                return error_response(f"不支持的权限模式: {mode}", status_code=400)

            self.plugin.config_manager.save_full_config(full_cfg)
            await self.plugin.apply_config_update()
            config_mutated = True
        elif action == "batch_reset_usage":
            raw_umos = payload.get("umos")
            umos = [
                str(u or "").strip()
                for u in (raw_umos if isinstance(raw_umos, list) else [])
                if str(u or "").strip()
            ]
            if not umos:
                return error_response("请至少选择一个会话", status_code=400)
            self.plugin.usage_manager.reset_session_today_usage(umos)
        else:
            return error_response(f"不支持的操作: {action}", status_code=400)

        response: dict[str, Any] = {
            "ok": True,
            "session_models": self.plugin.session_model_store.all(),
            "known_sessions": await self._collect_known_sessions(),
        }
        if config_mutated:
            latest = self.plugin.config_manager.export_full_config()
            response["user_limits"] = latest.get("user_limits", {})
            response["safety_audit"] = latest.get("safety_audit", {})
        return json_response(response)

    async def page_upload_config_file(self, kind: str = "preset"):
        """Upload one preset or persona reference image into AstrBot config storage."""
        normalized_kind = str(kind or "preset").strip().lower()
        folder = CONFIG_UPLOAD_FOLDERS.get(normalized_kind)
        if not folder:
            return error_response(
                f"不支持的文件类别: {normalized_kind}", status_code=400
            )

        files = await request.files()
        upload = files.get("file")
        if not isinstance(upload, PluginUploadFile):
            return error_response("缺少上传文件", status_code=400)

        data = await upload.read()
        max_mb = self.plugin.config_manager.usage_settings.max_image_size_mb
        if not data:
            return error_response("上传文件为空", status_code=400)
        if len(data) > max_mb * 1024 * 1024:
            return error_response(f"参考图超过大小限制 ({max_mb}MB)", status_code=400)

        image_data = self.plugin.image_processor.validate_image_data(
            data,
            log_source=upload.filename or "Page config upload",
        )
        if not image_data:
            return error_response("上传文件不是受支持的图片", status_code=400)

        fallback_ext = GENERATED_IMAGE_EXTENSIONS.get(image_data.mime_type, ".png")
        base_name = _sanitize_upload_filename(upload.filename or "", fallback_ext)
        digest = hashlib.md5(data).hexdigest()[:8]
        stem = Path(base_name).stem
        ext = Path(base_name).suffix
        filename = f"{stem}_{digest}{ext}"
        rel_path = f"files/{folder}/{filename}"
        target_path = (self.plugin.data_dir / rel_path).resolve()
        try:
            target_path.relative_to(self.plugin.data_dir.resolve())
        except ValueError:
            return error_response("上传路径无效", status_code=400)

        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(data)
        return json_response(
            {
                "ok": True,
                "path": rel_path,
                "filename": filename,
                "mime_type": image_data.mime_type,
                "size": len(data),
                "data_url": (
                    f"data:{image_data.mime_type};base64,"
                    f"{base64.b64encode(data).decode('ascii')}"
                ),
            }
        )

    async def page_preview_config_file(self):
        """Return an inline data URL preview for one stored config image file."""
        raw_path = str(request.query.get("path", "") or "").strip()
        if not raw_path:
            return error_response("缺少 path 参数", status_code=400)
        if raw_path.startswith(("http://", "https://", "data:")):
            return json_response(
                {"data_url": raw_path, "filename": Path(raw_path).name}
            )

        normalized = raw_path.replace("\\", "/").lstrip("/")
        if not normalized.startswith("files/") or ".." in normalized.split("/"):
            return error_response("文件路径不受支持", status_code=400)

        target_path = (self.plugin.data_dir / normalized).resolve()
        try:
            target_path.relative_to((self.plugin.data_dir / "files").resolve())
        except ValueError:
            return error_response("文件路径非法", status_code=400)
        if not target_path.is_file():
            return error_response("文件不存在", status_code=404)
        size = target_path.stat().st_size
        if size > CONFIG_PREVIEW_MAX_BYTES:
            return error_response("图片过大，无法预览", status_code=413)
        mime_type = self._page_image_mime_type(target_path)
        data = target_path.read_bytes()
        return json_response(
            {
                "path": normalized,
                "filename": target_path.name,
                "mime_type": mime_type,
                "size": size,
                "data_url": (
                    f"data:{mime_type};base64,{base64.b64encode(data).decode('ascii')}"
                ),
            }
        )

    async def page_codex_oauth_status(self):
        """Return the supplier status and reusable credential labels."""
        store = self.plugin.codex_oauth_store
        try:
            provider_id = validate_provider_id(request.query.get("provider_id"))
            status = store.get_status(provider_id)
        except ValueError as exc:
            return error_response(str(exc), status_code=400)
        return json_response(
            {
                "ok": True,
                **status,
                "reusable_credentials": store.list_credentials(provider_id),
            }
        )

    async def page_codex_oauth_action(self, action: str):
        """Manage a supplier's authorization and read its Codex usage."""
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return error_response("请求体必须是 JSON 对象", status_code=400)
        store = self.plugin.codex_oauth_store
        try:
            provider_id = validate_provider_id(payload.get("provider_id"))
            proxy = str(payload.get("proxy") or "").strip() or None
            if action == "start":
                status = store.start_flow(provider_id)
            elif action == "complete":
                status = await store.complete_flow(
                    str(payload.get("input") or ""),
                    provider_id=provider_id,
                    proxy=proxy,
                )
            elif action == "refresh":
                await store.get_valid_credentials(
                    provider_id, proxy=proxy, force_refresh=True
                )
                status = store.get_status(provider_id)
            elif action == "usage":
                limits = await store.fetch_usage(provider_id, proxy=proxy)
                return json_response({"ok": True, "limits": limits})
            elif action == "disconnect":
                status = store.disconnect(provider_id)
            elif action in {"reuse", "duplicate"}:
                status = store.copy_credentials(
                    validate_provider_id(payload.get("source_provider_id")),
                    provider_id,
                    required=action == "reuse",
                )
            else:
                return error_response("不支持的授权操作", status_code=404)
        except ValueError as exc:
            return error_response(str(exc), status_code=400)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                f"{LOG} Codex OAuth {action} 失败: {safe_log_text(exc, 160)}"
            )
            return error_response(
                "Codex OAuth 操作失败，请检查网络和插件日志", status_code=500
            )
        return json_response(
            {
                "ok": True,
                **status,
                "reusable_credentials": store.list_credentials(provider_id),
            }
        )
