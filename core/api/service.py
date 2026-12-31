"""Implementation of the official AstrBot image generation service."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from ...service_protocol import (
    DEFAULT_SOURCE,
    ImageGenerationModelList,
    ImageGenerationOperationResult,
    ImageGenerationResult,
    ImageGenerationService,
    ImageGenerationSubmitResult,
    ImageGenerationTaskSnapshot,
    ReferenceImageData,
    ReferenceImageSource,
)
from ..shared.logging import safe_log_text
from ..tasks.models import GenerationTask
from .models import PublicAPIResultCode
from .submission import submit_image_generation

if TYPE_CHECKING:
    from ...main import ImageGenerationPlugin


class ImageGenerationServiceImpl(ImageGenerationService):
    """Publish image generation using the plugin task manager and submission flow."""

    def __init__(self, plugin: ImageGenerationPlugin) -> None:
        self._plugin = plugin

    async def submit_generation_task(
        self,
        *,
        prompt: str = "",
        pixels: str = "",
        strict_edit: bool = False,
        negative_prompt: str | None = None,
        parameters: dict | None = None,
        gif_requested: bool = False,
        unified_msg_origin: str | None = None,
        source: str = DEFAULT_SOURCE,
        image_count: int | None = None,
        aspect_ratio: str | None = None,
        resolution: str | None = None,
        reference_image_sources: ReferenceImageSource | None = None,
        reference_image_data: list[ReferenceImageData] | None = None,
        presets: str | list[str] | None = None,
        personas: str | list[str] | None = None,
        is_admin: bool = False,
        sender_id: str | None = None,
        group_id: str | None = None,
        caller_type: str = "auto",
        model: str | None = None,
    ) -> ImageGenerationSubmitResult:
        """Submit a background image generation task and return its task id."""
        result = await submit_image_generation(
            self._plugin,
            prompt=prompt,
            pixels=pixels,
            strict_edit=strict_edit,
            negative_prompt=negative_prompt,
            parameters={} if parameters is None else parameters,
            gif_requested=gif_requested,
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
            requested_model=model,
        )
        return ImageGenerationSubmitResult(
            ok=result.ok,
            code=result.code,
            message=result.message,
            task_id=result.task_id,
            error=result.error,
        )

    async def get_generation_task(
        self,
        task_id: str,
        *,
        unified_msg_origin: str | None = None,
    ) -> ImageGenerationTaskSnapshot | None:
        """Return one task snapshot by task id."""
        record = self._plugin.task_manager.get_generation_task(task_id.strip())
        if (
            record
            and unified_msg_origin is not None
            and unified_msg_origin != record.unified_msg_origin
        ):
            return None
        return self._snapshot(record) if record else None

    async def cancel_generation_task(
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
        unified_msg_origin: str | None = None,
        timeout_seconds: float | None = None,
    ) -> ImageGenerationResult:
        """Wait until a task finishes and return generated image paths."""
        normalized_task_id = task_id.strip()
        task_manager = self._plugin.task_manager
        record = task_manager.get_generation_task(normalized_task_id)
        if (
            record
            and unified_msg_origin is not None
            and record.unified_msg_origin != unified_msg_origin
        ):
            record = None
        if record and record.is_active:
            record = await task_manager.wait_generation_task_done(
                normalized_task_id, timeout_seconds=timeout_seconds
            ) or task_manager.get_generation_task(normalized_task_id)
        if not record:
            message = f"任务不存在: {normalized_task_id}"
            return ImageGenerationResult(
                ok=False,
                code=PublicAPIResultCode.NOT_FOUND.value,
                message=message,
                task_id=normalized_task_id,
                paths=[],
                error=message,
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

        snapshot = record.snapshot()
        if snapshot.artifacts:
            return ImageGenerationResult(
                ok=True,
                code=PublicAPIResultCode.SUCCEEDED.value,
                message=record.message or "任务已完成",
                task_id=normalized_task_id,
                paths=list(snapshot.paths),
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
            paths=list(snapshot.paths),
            error=record.error,
        )

    async def generate_image_files(
        self,
        *,
        prompt: str = "",
        pixels: str = "",
        strict_edit: bool = False,
        negative_prompt: str | None = None,
        parameters: dict | None = None,
        gif_requested: bool = False,
        unified_msg_origin: str | None = None,
        source: str = DEFAULT_SOURCE,
        image_count: int | None = None,
        aspect_ratio: str | None = None,
        resolution: str | None = None,
        reference_image_sources: ReferenceImageSource | None = None,
        reference_image_data: list[ReferenceImageData] | None = None,
        presets: str | list[str] | None = None,
        personas: str | list[str] | None = None,
        is_admin: bool = False,
        sender_id: str | None = None,
        group_id: str | None = None,
        caller_type: str = "auto",
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> ImageGenerationResult:
        """Submit an image generation task and wait for local image file paths."""
        submit_result = await self.submit_generation_task(
            prompt=prompt,
            pixels=pixels,
            strict_edit=strict_edit,
            negative_prompt=negative_prompt,
            parameters={} if parameters is None else parameters,
            gif_requested=gif_requested,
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
        task_id = submit_result["task_id"]
        if not submit_result["ok"] or not task_id:
            return ImageGenerationResult(
                ok=False,
                code=submit_result["code"],
                message=submit_result["message"],
                task_id=task_id or "",
                paths=[],
                error=submit_result["error"] or submit_result["message"],
            )
        return await self.wait_generation_result(
            task_id,
            timeout_seconds=timeout_seconds,
        )

    async def list_models(
        self, unified_msg_origin: str | None = None
    ) -> ImageGenerationModelList:
        """Read the configured options and the session and global model keys."""
        available, current, global_default = self._plugin.router.get_generation_models(
            unified_msg_origin
        )
        return ImageGenerationModelList(
            available_models=available,
            model_details=deepcopy(
                {
                    **self._plugin.config_manager.catalog,
                    **self._plugin.config_manager.route_options,
                }
            ),
            current_model=current,
            global_default_model=global_default,
        )

    def _snapshot(
        self,
        record: GenerationTask,
    ) -> ImageGenerationTaskSnapshot:
        snapshot = record.snapshot()
        request_stats = dict(snapshot.stats)
        effective = record.effective
        return ImageGenerationTaskSnapshot(
            task_id=record.task_id,
            status=record.status.value,
            active=record.is_active,
            model=record.model,
            native_size=effective.native_size,
            negative_prompt=record.negative_prompt,
            parameters=record.parameters,
            effective_negative_prompt=effective.negative_prompt,
            effective_parameters=effective.parameters,
            remote_jobs=record.remote_status(),
            source=record.source,
            requested_count=record.requested_count,
            result_count=snapshot.result_count,
            reference_image_count=record.reference_image_count,
            aspect_ratio=record.aspect_ratio,
            resolution=record.resolution,
            result_paths=list(snapshot.paths),
            error=record.error,
            message=record.message,
            created_at=record.created_at.isoformat(),
            started_at=record.started_at.isoformat() if record.started_at else None,
            finished_at=record.finished_at.isoformat() if record.finished_at else None,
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
