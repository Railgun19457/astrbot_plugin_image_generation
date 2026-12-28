"""Reference image collection helpers."""

from __future__ import annotations

import hashlib
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from astrbot.api import logger

from ..shared.logging import log_prefix, safe_log_text
from ..shared.types import ImageCapability, ImageData

if TYPE_CHECKING:
    from astrbot.api.event import AstrMessageEvent

    from ..generation.image_processor import ImageProcessor


from ..references.avatar import AvatarReference
from ..tasks.models import GenerationTaskCreationError, GenerationTaskStatus

LOG = log_prefix("Reference")
MAX_CONTEXT_IMAGE_SCAN_MESSAGES = 20

# Reference sources stay in separate collectors. Add a source only in the
# collector that already owns it; do not merge these rules behind switches.
#
# | Source | Command | Tool | Current-message cache |
# | --- | --- | --- | --- |
# | Current image | yes | only with use_context_images | stores direct images |
# | Replied image | yes | only with use_context_images | no |
# | Mention avatar | yes | only avatar_references IDs | no |
# | Explicit URL/path | no | reference_images | no |
# | Preset/persona image | supplied names | supplied names | no |
# | Recent context cache | no | fallback for use_context_images | owner |


class ContextReferenceImageNotFoundError(Exception):
    """Raised when an image edit requested chat context but none was usable."""


def ensure_image_data(item: ImageData | tuple[bytes, str]) -> ImageData:
    """Normalize legacy (data, mime) tuples into ImageData."""
    if isinstance(item, ImageData):
        return item
    data, mime = item
    return ImageData(data=data, mime_type=mime)


def normalize_string_items(raw: Any) -> list[str]:
    """Normalize one or many string-like values from tool arguments."""
    if raw is None:
        return []
    if isinstance(raw, str):
        item = raw.strip()
        return [item] if item else []
    if isinstance(raw, dict):
        for key in ("url", "path", "file", "name"):
            if items := normalize_string_items(raw.get(key)):
                return items
        return []
    if isinstance(raw, Iterable):
        items: list[str] = []
        for value in raw:
            items.extend(normalize_string_items(value))
        return items
    item = str(raw).strip()
    return [item] if item else []


def image_reference_from_part(part: Any) -> str | None:
    """Extract one image reference from an OpenAI-style or AstrBot content part.

    AstrBot persists ``ImageURLPart`` as ``{"image_url": "https://..."}``, while
    assembled provider context uses ``{"image_url": {"url": "data:image/..."}}``.
    """
    part_type = (
        part.get("type") if isinstance(part, dict) else getattr(part, "type", None)
    )
    if part_type != "image_url":
        return None

    image_url = (
        part.get("image_url")
        if isinstance(part, dict)
        else getattr(part, "image_url", None)
    )
    if isinstance(image_url, dict):
        image_url = image_url.get("url")
    elif isinstance(image_url, str):
        image_url = image_url.strip()
    else:
        image_url = getattr(image_url, "url", None)

    if isinstance(image_url, str) and image_url.strip():
        return image_url.strip()
    return None


def extract_latest_user_context_images(
    messages: Any,
    *,
    message_limit: int = MAX_CONTEXT_IMAGE_SCAN_MESSAGES,
) -> list[str]:
    """Return image references from the latest recent image-bearing user message."""
    if (
        not isinstance(messages, Iterable)
        or isinstance(
            messages,
            (str, bytes, bytearray, dict),
        )
        or message_limit <= 0
    ):
        return []

    recent_messages = deque(messages, maxlen=message_limit)
    for message in reversed(recent_messages):
        role = (
            message.get("role")
            if isinstance(message, dict)
            else getattr(
                message,
                "role",
                None,
            )
        )
        if role != "user":
            continue
        content = (
            message.get("content")
            if isinstance(message, dict)
            else getattr(
                message,
                "content",
                None,
            )
        )
        if not isinstance(content, Iterable) or isinstance(
            content,
            (str, bytes, bytearray, dict),
        ):
            continue

        references = [
            reference
            for part in content
            if (reference := image_reference_from_part(part))
        ]
        if references:
            return references
    return []


def deduplicate_reference_images(
    images_data: list[ImageData],
    *,
    task_id: str | None = None,
    log_context: str = "Reference",
) -> list[ImageData]:
    """Remove duplicate reference images by content hash."""
    if len(images_data) < 2:
        return images_data

    unique_images: list[ImageData] = []
    seen_hashes: set[str] = set()
    duplicate_count = 0
    for image in images_data:
        image = ensure_image_data(image)
        digest = hashlib.sha256(image.data).hexdigest()
        if digest in seen_hashes:
            duplicate_count += 1
            continue
        seen_hashes.add(digest)
        unique_images.append(image)

    if duplicate_count:
        task_log = log_prefix(log_context, task_id) if task_id else LOG
        logger.debug(f"{task_log} 已忽略 {duplicate_count} 张重复参考图")
    return unique_images


@dataclass(frozen=True)
class ReferenceSource:
    label: str
    target: str
    required: bool = True


async def resolve_sources(processor, sources, workspace_dir, task_log):
    images = []
    for item in sources:
        image = await processor.download_image(item.target, workspace_dir=workspace_dir)
        if image:
            images.append(image)
        elif item.required:
            logger.warning(f"{task_log} {safe_log_text(item.label)}参考图获取失败")
            raise GenerationTaskCreationError(
                "invalid_reference_image", f"{item.label}参考图获取失败，请重新发送"
            )
    return images


async def collect_reference_images_from_templates(
    image_processor: ImageProcessor,
    template_images: list[tuple[str, str]],
    *,
    task_id: str | None = None,
    log_context: str = "Reference",
    workspace_dir: str | None = None,
) -> list[ImageData]:
    """Download all configured preset and persona reference images.

    Args:
        image_processor: Image processor used to download or read each image.
        template_images: ``(label, reference)`` pairs in application order.
        task_id: Optional task id used in log prefixes.
        log_context: Log prefix context name.
        workspace_dir: Workspace directory used to allow local file reads.

    Returns:
        Downloaded reference images; required entries must be available.
    """
    return await resolve_sources(
        image_processor,
        [ReferenceSource(label, url) for label, url in template_images],
        workspace_dir,
        log_prefix(log_context, task_id) if task_id else LOG,
    )


async def download_reference_images(
    image_processor: ImageProcessor,
    references: Any,
    *,
    reference_label: str,
    task_id: str | None = None,
    log_context: str = "Reference",
    workspace_dir: str | None = None,
) -> list[ImageData]:
    """Download explicit reference images from URLs or local file paths."""
    return await resolve_sources(
        image_processor,
        [
            ReferenceSource(reference_label, url)
            for url in normalize_string_items(references)
        ],
        workspace_dir,
        log_prefix(log_context, task_id) if task_id else LOG,
    )


async def collect_command_reference_images(
    image_processor: ImageProcessor,
    event: AstrMessageEvent,
    template_images: list[tuple[str, str]],
    *,
    task_id: str,
    required: bool = False,
) -> list[ImageData]:
    """Collect command template and message reference images."""
    workspace_dir = image_processor.workspace_dir_for_origin(
        getattr(event, "unified_msg_origin", None)
    )
    images_data = await collect_reference_images_from_templates(
        image_processor,
        template_images,
        task_id=task_id,
        log_context="Task",
        workspace_dir=workspace_dir,
    )
    images_data.extend(
        await image_processor.fetch_images_from_event(event, required=required)
    )
    return deduplicate_reference_images(
        images_data,
        task_id=task_id,
        log_context="Task",
    )


def parse_task_references(raw: Any) -> list[tuple[str, int]]:
    """Parse and validate ``task_references`` argument into ``(task_id, index)`` pairs."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise GenerationTaskCreationError(
            "invalid_task_reference",
            "task_references 必须是包含 task_id 和 index 的对象数组",
        )
    parsed: list[tuple[str, int]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise GenerationTaskCreationError(
                "invalid_task_reference",
                "task_references 中的每一项必须是包含 task_id 和 index 的对象",
            )
        task_id = str(item.get("task_id") or "").strip()
        index = item.get("index")
        if (
            not task_id
            or not isinstance(index, int)
            or isinstance(index, bool)
            or index < 1
        ):
            raise GenerationTaskCreationError(
                "invalid_task_reference",
                "task_references 需要有效的 task_id 字符串和从 1 开始的整数 index",
            )
        parsed.append((task_id, index))
    return parsed


async def collect_task_reference_images(
    image_processor: ImageProcessor,
    event: Any,
    task_references: list[tuple[str, int]],
    *,
    task_manager: Any,
    artifact_roots: tuple[Any, ...],
    task_id: str | None = None,
) -> list[ImageData]:
    """Resolve audited artifacts referenced from previous generation tasks."""
    if not task_references:
        return []
    if task_manager is None:
        raise GenerationTaskCreationError(
            "task_reference_unavailable",
            "任务管理器不可用，无法读取历史任务产物",
        )

    from ..delivery.access import owns_task
    from ..llm.artifacts import resolve_artifact_file

    task_log = log_prefix("LLMTool", task_id) if task_id else LOG
    images: list[ImageData] = []
    for ref_task_id, ref_index in task_references:
        record = task_manager.get_generation_task(ref_task_id)
        if not record or not owns_task(record, event):
            raise GenerationTaskCreationError(
                "task_not_found",
                f"未找到可访问的历史任务: {ref_task_id}",
            )
        if record.status != GenerationTaskStatus.SUCCEEDED or not record.artifacts:
            raise GenerationTaskCreationError(
                "task_reference_unavailable",
                f"历史任务 {ref_task_id} 没有可引用的已审核图片",
            )
        if ref_index < 1 or ref_index > len(record.artifacts):
            raise GenerationTaskCreationError(
                "task_reference_unavailable",
                f"历史任务 {ref_task_id} 不存在编号为 {ref_index} 的图片",
            )
        artifact = record.artifacts[ref_index - 1]
        resolved, reason = resolve_artifact_file(artifact.path, artifact_roots)
        if resolved is None:
            logger.warning(
                f"{task_log} 引用的历史产物不可用: {safe_log_text(artifact.artifact_id)} ({reason})"
            )
            raise GenerationTaskCreationError(
                "task_reference_unavailable",
                f"历史图片 {artifact.artifact_id} 不可用或已被清理",
            )
        image = await image_processor.download_image(str(resolved))
        if image is None:
            raise GenerationTaskCreationError(
                "task_reference_unavailable",
                f"历史图片 {artifact.artifact_id} 读取失败或已损坏",
            )
        images.append(image)
    return images


async def collect_tool_reference_images(
    image_processor: ImageProcessor,
    event: Any,
    *,
    capabilities: ImageCapability | None,
    reference_images: Any = None,
    context_images: Any = None,
    cached_context_images: list[ImageData] | None = None,
    use_context_images: bool = False,
    avatar_references: Any = None,
    template_images: list[tuple[str, str]] | None = None,
    task_references: list[tuple[str, int]] | None = None,
    task_manager: Any = None,
    artifact_roots: tuple[Any, ...] = (),
    task_id: str | None = None,
) -> list[ImageData]:
    """Collect LLM tool message, template, task-artifact, URL/path, and avatar references."""
    if capabilities is not None and not (capabilities & ImageCapability.IMAGE_TO_IMAGE):
        if (
            reference_images
            or use_context_images
            or avatar_references
            or template_images
            or task_references
        ):
            raise GenerationTaskCreationError(
                "invalid_reference_image", "当前模型不支持参考图"
            )
        return []

    images_data: list[ImageData] = []
    avatar_user_ids: set[str] = set()
    workspace_dir = image_processor.workspace_dir_for_origin(
        getattr(event, "unified_msg_origin", None)
    )

    context_source_images: list[ImageData] = []
    if use_context_images:
        # Only actual message images count here. Mention avatars are collected
        # later through avatar_references and must not block history or cache.
        context_source_images = await image_processor.fetch_message_images_from_event(
            event
        )
        if not context_source_images and cached_context_images:
            context_source_images = [
                ensure_image_data(image) for image in cached_context_images
            ]
        if not context_source_images and context_images:
            context_source_images = await download_reference_images(
                image_processor,
                context_images,
                reference_label="上下文",
                task_id=task_id,
                log_context="LLMTool",
                workspace_dir=workspace_dir,
            )
        if not context_source_images:
            raise ContextReferenceImageNotFoundError

    if template_images:
        images_data.extend(
            await collect_reference_images_from_templates(
                image_processor,
                template_images,
                task_id=task_id,
                log_context="LLMTool",
                workspace_dir=workspace_dir,
            )
        )

    images_data.extend(context_source_images)

    if task_references:
        images_data.extend(
            await collect_task_reference_images(
                image_processor,
                event,
                task_references,
                task_manager=task_manager,
                artifact_roots=artifact_roots,
                task_id=task_id,
            )
        )

    images_data.extend(
        await download_reference_images(
            image_processor,
            reference_images,
            reference_label="显式",
            task_id=task_id,
            log_context="LLMTool",
            workspace_dir=workspace_dir,
        )
    )

    for ref in normalize_string_items(avatar_references):
        avatar = AvatarReference.resolve(event, ref)
        if avatar.uid and avatar.uid in avatar_user_ids:
            continue
        images_data.append(await avatar.fetch(image_processor))
        avatar_user_ids.add(avatar.uid)

    return deduplicate_reference_images(
        images_data,
        task_id=task_id,
        log_context="LLMTool",
    )
