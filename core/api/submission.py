"""Shared background submission flow for Page and the inter-plugin API."""

from __future__ import annotations

from base64 import b64decode
from typing import TYPE_CHECKING

from astrbot.api import logger

from ...service_protocol import DEFAULT_SOURCE
from ..generation.submission import GenerationRequest
from ..references.collector import (
    collect_reference_images_from_templates,
    deduplicate_reference_images,
    download_reference_images,
)
from ..shared.logging import (
    format_log_event,
    log_prefix,
    mask_sensitive,
    safe_log_error_body,
)
from ..shared.types import ImageCapability, ImageData
from ..tasks.ids import new_task_id
from ..tasks.models import GenerationTaskCreationError
from .models import ImageGenerationSubmitResult, PublicAPIResultCode

if TYPE_CHECKING:
    from ...main import ImageGenerationPlugin
    from ...service_protocol import ReferenceImageData, ReferenceImageSource
    from ..adapters.generator import ImageGenerator


LOG = log_prefix("PublicAPI")
_TASK_CREATION_ERROR_CODES = {
    "template_not_found": PublicAPIResultCode.TEMPLATE_NOT_FOUND,
    "empty_prompt": PublicAPIResultCode.EMPTY_PROMPT,
    "prompt_blocked": PublicAPIResultCode.PROMPT_BLOCKED,
    "rate_limited": PublicAPIResultCode.RATE_LIMITED,
    PublicAPIResultCode.QUEUE_FULL.value: PublicAPIResultCode.QUEUE_FULL,
    PublicAPIResultCode.TASK_MANAGER_CLOSED.value: PublicAPIResultCode.TASK_MANAGER_CLOSED,
    PublicAPIResultCode.TASK_ID_CONFLICT.value: PublicAPIResultCode.TASK_ID_CONFLICT,
    PublicAPIResultCode.GENERATOR_NOT_INITIALIZED.value: PublicAPIResultCode.GENERATOR_NOT_INITIALIZED,
    PublicAPIResultCode.API_KEY_MISSING.value: PublicAPIResultCode.API_KEY_MISSING,
    PublicAPIResultCode.MODEL_NOT_FOUND.value: PublicAPIResultCode.MODEL_NOT_FOUND,
    PublicAPIResultCode.INVALID_REFERENCE_IMAGE.value: PublicAPIResultCode.INVALID_REFERENCE_IMAGE,
}


async def submit_image_generation(
    plugin: ImageGenerationPlugin,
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
    requested_model: str | None = None,
) -> ImageGenerationSubmitResult:
    """Prepare a background job for Page or the inter-plugin service."""
    scope = str(unified_msg_origin or "").strip()
    request_source = str(source or DEFAULT_SOURCE).strip() or DEFAULT_SOURCE
    use_usage_scope = bool(scope)
    safe_is_admin = bool(is_admin) if use_usage_scope else False
    task_id = new_task_id()

    async def collect(template_images, generator):
        return await _collect_reference_images(
            plugin,
            reference_image_sources=reference_image_sources,
            reference_image_data=reference_image_data,
            template_images=template_images,
            task_id=task_id,
            unified_msg_origin=scope,
            request_source=request_source,
            generator=generator,
        )

    try:
        record = await plugin.submission.submit(
            GenerationRequest(
                task_id=task_id,
                source=request_source,
                prompt=prompt,
                unified_msg_origin=scope,
                aspect_ratio=aspect_ratio or "",
                resolution=resolution or "",
                pixels=pixels,
                strict_edit=strict_edit,
                negative_prompt=negative_prompt,
                parameters={} if parameters is None else parameters,
                gif_requested=gif_requested,
                image_count=image_count,
                is_usage_limit_admin=safe_is_admin,
                sender_id=sender_id,
                group_id=group_id,
                caller_type=caller_type,
                presets=presets,
                personas=personas,
                auto_send=False,
                requested_model=requested_model,
            ),
            collect,
        )
        logger.debug(
            f"{log_prefix('PublicAPI', task_id)} "
            + format_log_event(
                "公共接口任务提交",
                调用方=request_source,
                用户=mask_sensitive(scope),
                数量=f"{record.requested_count}张",
                参考图=f"{record.reference_image_count}张",
            )
        )
    except GenerationTaskCreationError as exc:
        # submit() rolls back its own quota reservation.
        return _submit_error(
            _TASK_CREATION_ERROR_CODES.get(exc.code, PublicAPIResultCode.REJECTED),
            exc.message,
            error=exc.code,
        )
    except Exception as exc:
        logger.exception(
            f"{log_prefix('PublicAPI', task_id)} "
            + format_log_event(
                "公共接口提交失败",
                调用方=request_source,
            ),
        )
        return _submit_error(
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


def _submit_error(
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


async def _collect_reference_images(
    plugin: ImageGenerationPlugin,
    *,
    reference_image_sources: ReferenceImageSource | None,
    reference_image_data: list[ReferenceImageData] | None,
    template_images: list[tuple[str, str]],
    task_id: str,
    unified_msg_origin: str,
    request_source: str,
    generator: ImageGenerator | None,
) -> list[ImageData]:
    capabilities = generator.adapter.get_capabilities() if generator else None
    has_references = bool(
        template_images or reference_image_sources or reference_image_data
    )
    if capabilities is not None and not (capabilities & ImageCapability.IMAGE_TO_IMAGE):
        if has_references:
            raise GenerationTaskCreationError(
                "invalid_reference_image", "当前模型不支持参考图"
            )
        return []

    encoded_images = _decode_reference_images(plugin, reference_image_data)
    images_data: list[ImageData] = []
    workspace_dir = plugin.image_processor.workspace_dir_for_origin(unified_msg_origin)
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
    images_data.extend(encoded_images)
    return deduplicate_reference_images(
        images_data,
        task_id=task_id,
        log_context="PublicAPI",
    )


def _decode_reference_images(
    plugin: ImageGenerationPlugin,
    reference_image_data: list[ReferenceImageData] | None,
) -> list[ImageData]:
    error_code = PublicAPIResultCode.INVALID_REFERENCE_IMAGE.value
    if reference_image_data is None:
        return []
    if not isinstance(reference_image_data, list):
        raise GenerationTaskCreationError(error_code, "reference_image_data 必须为列表")

    images_data: list[ImageData] = []
    max_mb = plugin.config_manager.usage_settings.max_image_size_mb
    max_bytes = max_mb * 1024 * 1024
    max_encoded_length = ((max_bytes + 2) // 3) * 4
    for index, item in enumerate(reference_image_data, start=1):
        if not isinstance(item, dict):
            raise GenerationTaskCreationError(error_code, f"参考图 {index} 必须为字典")
        encoded = item.get("data_base64")
        mime_type = item.get("mime_type")
        source_url = item.get("source_url")
        if (
            not isinstance(encoded, str)
            or not encoded
            or not isinstance(mime_type, str)
            or not mime_type.strip()
            or (source_url is not None and not isinstance(source_url, str))
        ):
            raise GenerationTaskCreationError(error_code, f"参考图 {index} 的字段无效")
        size_error = f"参考图 {index} 超过大小限制 ({max_mb}MB)"
        if len(encoded) > max_encoded_length:
            raise GenerationTaskCreationError(error_code, size_error)
        try:
            data = b64decode(encoded, validate=True)
        except ValueError as exc:
            raise GenerationTaskCreationError(
                error_code, f"参考图 {index} 的 Base64 编码无效"
            ) from exc
        if len(data) > max_bytes:
            raise GenerationTaskCreationError(error_code, size_error)
        image_data = plugin.image_processor.validate_image_data(
            data,
            source_url=source_url,
            log_source=f"公共接口参考图 {index}",
        )
        if not image_data:
            raise GenerationTaskCreationError(
                error_code, f"参考图 {index} 不是受支持的图片"
            )
        images_data.append(image_data)
    return images_data
