"""Public API for inter-plugin image generation calls."""

from __future__ import annotations

from typing import Any

from astrbot.api import logger

from ..config.templates import (
    build_generation_prompt,
    extract_templates_from_prompt,
    format_template_summary,
    normalize_name_items,
    resolve_named_templates,
)
from ..generation.options import is_explicit_size, split_gif_prompt_option
from ..generation.reference_collector import (
    collect_reference_images_from_templates,
    deduplicate_reference_images,
    download_reference_images,
)
from ..shared.logging import (
    format_log_event,
    log_prefix,
    mask_sensitive,
    safe_log_error_body,
    safe_log_text,
)
from ..shared.types import ImageCapability, ImageData
from ..tasks.ids import new_task_id
from ..tasks.models import GenerationTaskCreationError, GenerationTaskRecord
from .models import (
    ImageGenerationOperationResult,
    ImageGenerationResult,
    ImageGenerationSubmitResult,
    ImageGenerationTaskSnapshot,
    PublicAPIResultCode,
)

LOG = log_prefix("PublicAPI")
DEFAULT_SOURCE = "公共接口"
DEFAULT_WAIT_POLL_INTERVAL_SECONDS = 0.5
TASK_CREATION_ERROR_CODES = {
    "rate_limited": PublicAPIResultCode.RATE_LIMITED,
    PublicAPIResultCode.QUEUE_FULL.value: PublicAPIResultCode.QUEUE_FULL,
    PublicAPIResultCode.TASK_MANAGER_CLOSED.value: PublicAPIResultCode.TASK_MANAGER_CLOSED,
    PublicAPIResultCode.TASK_ID_CONFLICT.value: PublicAPIResultCode.TASK_ID_CONFLICT,
}


class ImageGenerationPublicAPI:
    """Programmatic image generation API exposed to other AstrBot plugins."""

    def __init__(self, plugin: Any) -> None:
        self._plugin = plugin

    async def submit_generation_task(
        self,
        *,
        prompt: str = "",
        unified_msg_origin: str | None = None,
        source: str = DEFAULT_SOURCE,
        image_count: int | None = None,
        aspect_ratio: str | None = None,
        resolution: str | None = None,
        reference_image_sources: Any = None,
        reference_image_data: list[ImageData | tuple[bytes, str]] | None = None,
        presets: str | list[str] | None = None,
        personas: str | list[str] | None = None,
        is_admin: bool = False,
        sender_id: str | None = None,
        group_id: str | None = None,
        caller_type: str = "auto",
        model: str | None = None,
    ) -> ImageGenerationSubmitResult:
        """Submit a background image generation task and return its task id."""
        plugin = self._plugin
        scope = str(unified_msg_origin or "").strip()
        explicit_model = str(model or "").strip() or None
        generator, resolved_model = plugin.get_generator_for_session(
            scope or None,
            explicit_model=explicit_model,
        )
        if not generator or not generator.adapter:
            return self._submit_error(
                PublicAPIResultCode.GENERATOR_NOT_INITIALIZED,
                "生图生成器未初始化",
            )

        if not plugin.has_required_api_key(
            scope or None, explicit_model=explicit_model
        ):
            return self._submit_error(
                PublicAPIResultCode.API_KEY_MISSING,
                "未配置 API Key，无法生成图片",
            )

        request_source = str(source or DEFAULT_SOURCE).strip() or DEFAULT_SOURCE
        use_usage_scope = bool(scope)
        safe_is_admin = bool(is_admin) if use_usage_scope else False
        task_id = new_task_id()

        requested_count = plugin.normalize_image_count(
            image_count
            if image_count is not None
            else plugin.config_manager.default_image_count
        )
        final_aspect_ratio = aspect_ratio or plugin.config_manager.default_aspect_ratio
        final_resolution = resolution or plugin.config_manager.default_resolution
        prompt, gif_requested = split_gif_prompt_option(prompt)

        (
            final_prompt,
            final_aspect_ratio,
            final_resolution,
            matched_presets,
            matched_personas,
            template_images,
            parse_error,
        ) = self._build_prompt(
            prompt=prompt,
            presets=presets,
            personas=personas,
            aspect_ratio=str(final_aspect_ratio),
            resolution=str(final_resolution),
            fixed_aspect_ratio=(
                str(aspect_ratio) if is_explicit_size(aspect_ratio) else None
            ),
            fixed_resolution=(
                str(resolution) if is_explicit_size(resolution) else None
            ),
        )
        if parse_error:
            return self._submit_error(
                PublicAPIResultCode.TEMPLATE_NOT_FOUND,
                parse_error,
            )
        if not final_prompt:
            return self._submit_error(
                PublicAPIResultCode.EMPTY_PROMPT,
                "请提供图片生成提示词、预设或人设",
            )

        if use_usage_scope:
            check_result = plugin.usage_manager.check_rate_limit(
                scope,
                is_admin=safe_is_admin,
                requested_count=requested_count,
                sender_id=str(sender_id or "").strip(),
                group_id=str(group_id or "").strip(),
            )
            if isinstance(check_result, str):
                logger.info(
                    f"{LOG} "
                    + format_log_event(
                        "公共接口使用限制",
                        调用方=request_source,
                        用户=mask_sensitive(scope),
                        原因=safe_log_text(check_result),
                    )
                )
                return self._submit_error(
                    PublicAPIResultCode.RATE_LIMITED,
                    check_result,
                )

        prompt_allowed, prompt_reason = await plugin.safety_auditor.audit_prompt(
            final_prompt,
            scope,
        )
        if not prompt_allowed:
            return self._submit_error(
                PublicAPIResultCode.PROMPT_BLOCKED,
                f"提示词审核未通过: {prompt_reason}",
                error=prompt_reason,
            )

        if rejection := plugin.task_manager.get_generation_queue_rejection():
            code, message = rejection
            return self._submit_error(
                TASK_CREATION_ERROR_CODES.get(code, PublicAPIResultCode.REJECTED),
                message,
                error=code,
            )

        try:
            references = await self._collect_reference_images(
                reference_image_sources=reference_image_sources,
                reference_image_data=reference_image_data,
                template_images=template_images,
                task_id=task_id,
                unified_msg_origin=scope,
                request_source=request_source,
                generator=generator,
            )

            preset_summary, preset_label = format_template_summary(
                matched_presets,
                matched_personas,
            )
            record = plugin.create_generation_task(
                task_id=task_id,
                source=request_source,
                prompt=final_prompt,
                images_data=references,
                gif_requested=gif_requested,
                unified_msg_origin=scope,
                aspect_ratio=str(final_aspect_ratio),
                resolution=str(final_resolution),
                image_count=requested_count,
                is_usage_limit_admin=safe_is_admin,
                sender_id=sender_id,
                group_id=group_id,
                caller_type=caller_type,
                preset=preset_summary,
                preset_label=preset_label,
                presets=matched_presets,
                personas=matched_personas,
                auto_send=False,
                model=resolved_model,
            )
            logger.debug(
                f"{log_prefix('PublicAPI', task_id)} "
                + format_log_event(
                    "公共接口任务提交",
                    调用方=request_source,
                    用户=mask_sensitive(scope),
                    数量=f"{requested_count}张",
                    参考图=f"{len(references)}张",
                )
            )
        except GenerationTaskCreationError as exc:
            # create_generation_task() rolls back its own quota reservation.
            return self._submit_error(
                TASK_CREATION_ERROR_CODES.get(exc.code, PublicAPIResultCode.REJECTED),
                exc.message,
                error=exc.code,
            )
        except Exception as exc:
            logger.error(
                f"{log_prefix('PublicAPI', task_id)} "
                + format_log_event(
                    "公共接口提交失败",
                    调用方=request_source,
                    错误=safe_log_error_body(exc, 200),
                ),
                exc_info=True,
            )
            return self._submit_error(
                PublicAPIResultCode.REJECTED,
                f"生图任务提交失败: {safe_log_error_body(exc, 160)}",
                error=safe_log_error_body(exc, 200),
            )
        return ImageGenerationSubmitResult(
            ok=True,
            code=PublicAPIResultCode.ACCEPTED.value,
            message="任务已提交",
            task_id=record.task_id,
        )

    def get_generation_task(
        self,
        task_id: str,
    ) -> ImageGenerationTaskSnapshot | None:
        """Return one task snapshot by task id."""
        record = self._plugin.task_manager.get_generation_task(task_id.strip())
        return self._snapshot(record) if record else None

    def cancel_generation_task(
        self,
        task_id: str,
        *,
        unified_msg_origin: str | None = None,
    ) -> ImageGenerationOperationResult:
        """Cancel one active image generation task."""
        normalized_task_id = task_id.strip()
        scope = str(unified_msg_origin or "").strip() or None
        ok, message = self._plugin.task_manager.cancel_generation_task(
            normalized_task_id,
            unified_msg_origin=scope,
        )
        return ImageGenerationOperationResult(
            ok=ok,
            code=(
                PublicAPIResultCode.CANCEL_REQUESTED.value
                if ok
                else PublicAPIResultCode.CANCEL_FAILED.value
            ),
            message=message,
            task_id=normalized_task_id,
            error="" if ok else message,
        )

    async def wait_generation_result(
        self,
        task_id: str,
        *,
        timeout_seconds: float | None = None,
        poll_interval_seconds: float = DEFAULT_WAIT_POLL_INTERVAL_SECONDS,
    ) -> ImageGenerationResult:
        """Wait until a task finishes and return generated image paths."""
        _ = poll_interval_seconds  # Kept for backward-compatible signatures.
        normalized_task_id = task_id.strip()
        record = self._plugin.task_manager.get_generation_task(normalized_task_id)
        if not record:
            return ImageGenerationResult(
                ok=False,
                code=PublicAPIResultCode.NOT_FOUND.value,
                message=f"任务不存在: {normalized_task_id}",
                task_id=normalized_task_id,
                paths=[],
                error=f"任务不存在: {normalized_task_id}",
            )

        if record.is_active:
            record = await self._plugin.task_manager.wait_generation_task_done(
                normalized_task_id,
                timeout_seconds=timeout_seconds,
            )
            if not record:
                current_record = self._plugin.task_manager.get_generation_task(
                    normalized_task_id
                )
                if current_record and not current_record.is_active:
                    record = current_record
                elif current_record:
                    return ImageGenerationResult(
                        ok=False,
                        code=PublicAPIResultCode.TIMEOUT.value,
                        message="等待任务完成超时",
                        task_id=normalized_task_id,
                        paths=[],
                        error="等待任务完成超时",
                    )
                else:
                    return ImageGenerationResult(
                        ok=False,
                        code=PublicAPIResultCode.NOT_FOUND.value,
                        message=f"任务不存在: {normalized_task_id}",
                        task_id=normalized_task_id,
                        paths=[],
                        error=f"任务不存在: {normalized_task_id}",
                    )

        if record.is_active:
            return ImageGenerationResult(
                ok=False,
                code=PublicAPIResultCode.TIMEOUT.value,
                message="等待任务完成超时",
                task_id=normalized_task_id,
                paths=[],
                error="等待任务完成超时",
            )

        if record.status.value == "succeeded" and record.result_paths:
            return ImageGenerationResult(
                ok=True,
                code=PublicAPIResultCode.SUCCEEDED.value,
                message=record.message or "任务已完成",
                task_id=normalized_task_id,
                paths=list(record.result_paths),
            )
        if record.status.value == "succeeded":
            return ImageGenerationResult(
                ok=False,
                code=PublicAPIResultCode.NO_RESULT.value,
                message="任务已完成但没有生成图片路径",
                task_id=normalized_task_id,
                paths=[],
                error="任务已完成但没有生成图片路径",
            )
        return ImageGenerationResult(
            ok=False,
            code=PublicAPIResultCode.from_task_status(record.status.value).value,
            message=record.error or record.message or record.status_label,
            task_id=normalized_task_id,
            paths=list(record.result_paths),
            error=record.error,
        )

    async def generate_image_files(
        self,
        *,
        prompt: str = "",
        unified_msg_origin: str | None = None,
        source: str = DEFAULT_SOURCE,
        image_count: int | None = None,
        aspect_ratio: str | None = None,
        resolution: str | None = None,
        reference_image_sources: Any = None,
        reference_image_data: list[ImageData | tuple[bytes, str]] | None = None,
        presets: str | list[str] | None = None,
        personas: str | list[str] | None = None,
        is_admin: bool = False,
        sender_id: str | None = None,
        group_id: str | None = None,
        caller_type: str = "auto",
        model: str | None = None,
        timeout_seconds: float | None = None,
        poll_interval_seconds: float = DEFAULT_WAIT_POLL_INTERVAL_SECONDS,
    ) -> ImageGenerationResult:
        """Submit an image generation task and wait for local image file paths."""
        submit_result = await self.submit_generation_task(
            prompt=prompt,
            unified_msg_origin=unified_msg_origin,
            source=source,
            image_count=image_count,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            reference_image_sources=reference_image_sources,
            reference_image_data=reference_image_data,
            presets=presets,
            personas=personas,
            is_admin=is_admin,
            sender_id=sender_id,
            group_id=group_id,
            caller_type=caller_type,
            model=model,
        )
        if not submit_result.ok or not submit_result.task_id:
            return ImageGenerationResult(
                ok=False,
                code=submit_result.code,
                message=submit_result.message,
                task_id=submit_result.task_id or "",
                paths=[],
                error=submit_result.error or submit_result.message,
            )
        return await self.wait_generation_result(
            submit_result.task_id,
            timeout_seconds=timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
        )

    def _submit_error(
        self,
        code: PublicAPIResultCode,
        message: str,
        *,
        error: str = "",
    ) -> ImageGenerationSubmitResult:
        return ImageGenerationSubmitResult(
            ok=False,
            code=code.value,
            message=message,
            error=error or message,
        )

    def _snapshot(
        self,
        record: GenerationTaskRecord,
    ) -> ImageGenerationTaskSnapshot:
        request_stats = record.request_stats
        return ImageGenerationTaskSnapshot(
            task_id=record.task_id,
            status=record.status.value,
            active=record.is_active,
            source=record.source,
            requested_count=record.requested_count,
            result_count=record.result_count,
            reference_image_count=record.reference_image_count,
            aspect_ratio=record.aspect_ratio,
            resolution=record.resolution,
            result_paths=list(record.result_paths),
            error=record.error,
            message=record.message,
            created_at=record.created_at,
            started_at=record.started_at,
            finished_at=record.finished_at,
            duration_seconds=record.duration_seconds,
            request_stats=dict(request_stats),
            items=[
                {
                    "index": item.index,
                    "status": item.status.value,
                    "result_count": item.result_count,
                    "error": safe_log_text(item.error, 160) if item.error else "",
                    "retry_attempts": item.retry_attempts,
                    "max_retry_attempts": item.max_retry_attempts,
                }
                for item in sorted(
                    record.items.values(), key=lambda task_item: task_item.index
                )
            ],
            finished_request_count=request_stats["finished"],
            running_request_count=request_stats["running"],
            pending_request_count=request_stats["pending"],
            failed_request_count=request_stats["failed"],
            cancelled_request_count=request_stats["cancelled"],
        )

    def _build_prompt(
        self,
        *,
        prompt: str,
        presets: str | list[str] | None,
        personas: str | list[str] | None,
        aspect_ratio: str,
        resolution: str,
        fixed_aspect_ratio: str | None = None,
        fixed_resolution: str | None = None,
    ) -> tuple[
        str,
        str,
        str,
        list[str],
        list[str],
        list[tuple[str, str]],
        str | None,
    ]:
        config_manager = self._plugin.config_manager
        (
            preset_prompts,
            aspect_ratio,
            resolution,
            matched_presets,
            template_images,
            error,
        ) = resolve_named_templates(
            normalize_name_items(presets),
            config_manager.presets,
            kind="preset",
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        if error:
            return "", aspect_ratio, resolution, [], [], [], error
        (
            persona_prompts,
            aspect_ratio,
            resolution,
            matched_personas,
            persona_images,
            error,
        ) = resolve_named_templates(
            normalize_name_items(personas),
            config_manager.personas,
            kind="persona",
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )
        if error:
            return "", aspect_ratio, resolution, [], [], [], error
        extra_prompt = str(prompt or "").strip()
        if config_manager.match_templates_in_prompt_body:
            (
                extra_prompt,
                aspect_ratio,
                resolution,
                extra_preset_prompts,
                extra_persona_prompts,
                extra_presets,
                extra_personas,
                extra_template_images,
            ) = extract_templates_from_prompt(
                extra_prompt,
                config_manager.prompt_body_presets(),
                config_manager.prompt_body_personas(),
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                skip_names=[*matched_presets, *matched_personas],
            )
            preset_prompts.extend(extra_preset_prompts)
            persona_prompts.extend(extra_persona_prompts)
            matched_presets.extend(extra_presets)
            matched_personas.extend(extra_personas)
            template_images.extend(extra_template_images)

        if fixed_aspect_ratio:
            aspect_ratio = fixed_aspect_ratio
        if fixed_resolution:
            resolution = fixed_resolution

        final_prompt = build_generation_prompt(
            preset_prompts=preset_prompts,
            persona_prompts=persona_prompts,
            extra_prompt=extra_prompt,
        )
        return (
            final_prompt,
            aspect_ratio,
            resolution,
            matched_presets,
            matched_personas,
            template_images,
            None,
        )

    async def _collect_reference_images(
        self,
        *,
        reference_image_sources: Any,
        reference_image_data: list[ImageData] | None,
        template_images: list[tuple[str, str]],
        task_id: str,
        unified_msg_origin: str | None = None,
        request_source: str = DEFAULT_SOURCE,
        generator: Any = None,
    ) -> list[ImageData]:
        plugin = self._plugin
        active_generator = generator or plugin.generator
        if not active_generator or not active_generator.adapter:
            return []
        capabilities = active_generator.adapter.get_capabilities()
        has_references = bool(
            template_images or reference_image_sources or reference_image_data
        )
        if not (capabilities & ImageCapability.IMAGE_TO_IMAGE):
            if has_references:
                logger.debug(
                    f"{log_prefix('PublicAPI', task_id)} "
                    + format_log_event(
                        "公共接口参考图忽略",
                        调用方=request_source,
                        原因="当前适配器不支持参考图",
                    )
                )
            return []

        images_data: list[ImageData] = []
        workspace_dir = plugin.image_processor.workspace_dir_for_origin(
            unified_msg_origin
        )
        if template_images:
            images_data.extend(
                await collect_reference_images_from_templates(
                    plugin.image_processor,
                    template_images,
                    task_id=task_id,
                    log_context="PublicAPI",
                    workspace_dir=workspace_dir,
                )
            )
        images_data.extend(
            await download_reference_images(
                plugin.image_processor,
                reference_image_sources,
                reference_label="公共接口",
                task_id=task_id,
                log_context="PublicAPI",
                workspace_dir=workspace_dir,
            )
        )
        images_data.extend(self._normalize_reference_image_data(reference_image_data))
        return deduplicate_reference_images(
            images_data,
            task_id=task_id,
            log_context="PublicAPI",
        )

    def _normalize_reference_image_data(
        self,
        reference_image_data: list[ImageData] | None,
    ) -> list[ImageData]:
        images_data: list[ImageData] = []
        max_size = self._plugin.config_manager.usage_settings.max_image_size_mb
        for item in reference_image_data or []:
            source_url = None
            if isinstance(item, ImageData):
                data = item.data
                source_url = item.source_url
            else:
                try:
                    data, _mime = item
                except (TypeError, ValueError):
                    logger.debug(f"{LOG} 已忽略格式错误的二进制参考图")
                    continue
            if isinstance(data, bytearray):
                data = bytes(data)
            if not isinstance(data, bytes) or not data:
                logger.debug(f"{LOG} 已忽略空的二进制参考图")
                continue
            if len(data) > max_size * 1024 * 1024:
                logger.debug(f"{LOG} 已忽略超过大小限制的二进制参考图 ({max_size}MB)")
                continue
            image_data = self._plugin.image_processor.validate_image_data(
                data,
                source_url=source_url,
                log_source=source_url or "公共接口二进制参考图",
            )
            if image_data:
                images_data.append(image_data)
        return images_data
