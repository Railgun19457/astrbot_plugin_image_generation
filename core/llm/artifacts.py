"""Artifact access boundary, metadata inspection, and visual preview helpers."""

from __future__ import annotations

import asyncio
import base64
import mimetypes
import os
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from ..tasks.models import GeneratedArtifact, GenerationTask

INSPECT_MAX_IMAGES = 4
INSPECT_MAX_EDGE = 768
INSPECT_MAX_SOURCE_PIXELS = 40_000_000
INSPECT_MAX_SOURCE_BYTES = 32 * 1024 * 1024
INSPECT_MAX_TOTAL_PREVIEW_BYTES = 1_500_000

ARTIFACT_IMAGE_MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".heif": "image/heif",
}


def allowed_artifact_roots(plugin: Any) -> tuple[Path, ...]:
    """Return canonical allowed root directories for generated task artifacts.

    Admin-managed template resources (such as ``data_dir/files``) and staged
    input references (``pending_task_refs``) are intentionally excluded.
    """
    candidates = [
        getattr(plugin, "image_temp_dir", None),
        getattr(plugin, "persisted_image_dir", None),
        getattr(plugin, "astrbot_temp_dir", None),
    ]
    roots: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate:
            continue
        resolved = Path(os.path.realpath(os.fspath(candidate)))
        key = os.path.normcase(str(resolved))
        if key in seen:
            continue
        seen.add(key)
        roots.append(resolved)
    return tuple(roots)


def _is_within_roots(path: Path, roots: tuple[Path, ...]) -> bool:
    """Return whether canonical ``path`` is inside at least one allowed root."""
    norm_path = os.path.normcase(str(path))
    for root in roots:
        norm_root = os.path.normcase(str(root))
        try:
            if os.path.commonpath([norm_root, norm_path]) == norm_root:
                return True
        except ValueError:
            continue
    return False


def guess_image_mime(path: Path) -> str:
    """Return a safe image MIME type inferred from file suffix."""
    suffix = path.suffix.lower()
    if suffix in ARTIFACT_IMAGE_MIME_TYPES:
        return ARTIFACT_IMAGE_MIME_TYPES[suffix]
    guessed, _ = mimetypes.guess_type(path.name)
    if guessed and guessed.startswith("image/"):
        return guessed
    return ""


def resolve_artifact_file(
    raw_path: str,
    roots: tuple[Path, ...],
) -> tuple[Path | None, str | None]:
    """Resolve and validate an artifact path against allowed output directories.

    Args:
        raw_path: Path recorded on ``GenerationTask.artifacts``.
        roots: Canonical allowed root directories.

    Returns:
        ``(resolved_path, None)`` when the file is readable and allowed, or
        ``(None, unavailable_reason)`` otherwise.
    """
    text = str(raw_path or "").strip()
    if not text:
        return None, "file_removed"
    if not roots:
        return None, "outside_allowed_dir"
    try:
        resolved = Path(os.path.realpath(text))
    except OSError:
        return None, "file_unreadable"
    if not _is_within_roots(resolved, roots):
        return None, "outside_allowed_dir"
    if not resolved.exists() or not resolved.is_file():
        return None, "file_removed"
    if not os.access(resolved, os.R_OK):
        return None, "file_unreadable"
    if not guess_image_mime(resolved):
        return None, "unsupported_file_type"
    return resolved, None


def parse_artifact_indices(
    raw_indices: Any,
    max_index: int,
) -> tuple[list[int] | None, str | None]:
    """Validate 1-based artifact indices and deduplicate in first-seen order."""
    if not isinstance(raw_indices, list) or not raw_indices:
        return None, "indices 必须为非空整数数组"
    deduped: list[int] = []
    seen: set[int] = set()
    for value in raw_indices:
        if not isinstance(value, int) or isinstance(value, bool):
            return None, "indices 中的每一项都必须是正整数"
        if value < 1 or value > max_index:
            return (
                None,
                f"编号 {value} 超出范围，有效范围为 1 到 {max_index}",
            )
        if value not in seen:
            seen.add(value)
            deduped.append(value)
    return deduped, None


def artifact_delivery_state(record: GenerationTask, artifact: GeneratedArtifact) -> str:
    """Return current delivery state for one artifact."""
    if artifact.path in record.runtime.in_flight:
        return "in_flight"
    return artifact.delivery


def _inspect_one_artifact_sync(
    index: int,
    artifact: GeneratedArtifact,
    delivery: str,
    roots: tuple[Path, ...],
) -> dict[str, Any]:
    """Inspect one artifact file on disk without reading full pixel buffers."""
    resolved, reason = resolve_artifact_file(artifact.path, roots)
    entry = {
        "artifact_id": artifact.artifact_id,
        "index": index,
        "path": None,
        "available": False,
        "delivery": delivery,
    }
    if resolved is None:
        return {**entry, "unavailable_reason": reason or "file_removed"}

    try:
        size = resolved.stat().st_size
        with Image.open(resolved) as img:
            width, height = img.size
            mime = Image.MIME.get(img.format or "") or guess_image_mime(resolved)
            img.verify()
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        ValueError,
        SyntaxError,
    ):
        return {**entry, "unavailable_reason": "invalid_image"}
    except OSError:
        return {**entry, "unavailable_reason": "file_unreadable"}
    return {
        **entry,
        "path": str(resolved),
        "available": True,
        "size_bytes": size,
        "width": width,
        "height": height,
        "mime_type": mime,
    }


async def build_artifact_entries(
    plugin: Any,
    record: GenerationTask,
) -> list[dict[str, Any]]:
    """Build metadata entries for all published artifacts of one task."""
    artifacts = record.artifacts
    if not artifacts:
        return []
    roots = allowed_artifact_roots(plugin)
    items = [
        (index, artifact, artifact_delivery_state(record, artifact))
        for index, artifact in enumerate(artifacts, 1)
    ]

    def _run() -> list[dict[str, Any]]:
        return [
            _inspect_one_artifact_sync(index, artifact, delivery, roots)
            for index, artifact, delivery in items
        ]

    return await asyncio.to_thread(_run)


def check_vision_support(plugin: Any, context: Any, event: Any) -> tuple[bool, str]:
    """Verify that the framework and active session chat model support image input."""
    star_ctx = getattr(plugin, "context", None) or getattr(
        getattr(context, "context", None), "context", None
    )
    if star_ctx is None or not hasattr(star_ctx, "get_using_provider"):
        return False, "当前环境无法验证对话模型的视觉能力"

    umo = getattr(event, "unified_msg_origin", None)
    try:
        provider = star_ctx.get_using_provider(umo=umo)
    except Exception:
        return False, "无法获取当前会话使用的对话模型"

    if provider is None:
        return False, "当前会话未配置可用的对话模型"

    provider_config = getattr(provider, "provider_config", None)
    if not isinstance(provider_config, dict):
        return False, "无法确认当前对话模型的视觉能力"

    modalities = provider_config.get("modalities", None)
    if isinstance(modalities, list) and modalities:
        if "image" not in modalities:
            return False, "当前对话模型未启用图像输入能力"
        return True, ""

    model_id = ""
    get_model = getattr(provider, "get_model", None)
    if callable(get_model):
        try:
            model_id = str(get_model() or "").strip()
        except Exception:
            model_id = ""
    if not model_id:
        model_id = str(provider_config.get("model") or "").strip()

    try:
        from astrbot.core.utils.llm_metadata import LLM_METADATAS

        metadata = LLM_METADATAS.get(model_id) if model_id else None
    except Exception:
        metadata = None

    if isinstance(metadata, dict):
        input_modalities = (metadata.get("modalities") or {}).get("input")
        if isinstance(input_modalities, list) and input_modalities:
            if "image" in input_modalities:
                return True, ""
            return False, "当前对话模型不支持图像输入"

    # Match AstrBot's legacy empty-list semantics for migrated providers.
    if modalities == []:
        return True, ""

    return False, "当前对话模型未声明支持图像输入能力"


def _render_single_preview_sync(
    resolved: Path,
    *,
    max_edge: int,
    max_bytes: int,
) -> tuple[dict[str, Any] | None, str | None]:
    """Create a downscaled JPEG preview in memory without touching the source file."""
    try:
        size_bytes = resolved.stat().st_size
    except OSError:
        return None, "file_removed"
    if size_bytes <= 0:
        return None, "file_unreadable"
    if size_bytes > INSPECT_MAX_SOURCE_BYTES:
        return None, "source_too_large"

    try:
        with Image.open(resolved) as img:
            orig_width, orig_height = img.size
            if orig_width <= 0 or orig_height <= 0:
                return None, "invalid_image"
            if orig_width * orig_height > INSPECT_MAX_SOURCE_PIXELS:
                return None, "pixel_limit_exceeded"

            orig_mime = (
                Image.MIME.get(img.format or "")
                or guess_image_mime(resolved)
                or "image/png"
            )
            n_frames = int(getattr(img, "n_frames", 1) or 1)
            is_animated = bool(
                getattr(img, "is_animated", False)
                or n_frames > 1
                or orig_mime == "image/gif"
            )
            if is_animated:
                img.seek(0)
            frame = ImageOps.exif_transpose(img)
            if frame.mode in {"RGBA", "LA"} or (
                frame.mode == "P" and "transparency" in frame.info
            ):
                rgba = frame.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.getchannel("A"))
                rgb = background
            else:
                rgb = frame.convert("RGB")
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        return None, "file_unreadable"

    if max(rgb.size) > max_edge:
        rgb.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    prev_width, prev_height = rgb.size

    encoded: bytes | None = None
    for quality in (82, 70, 55):
        buf = BytesIO()
        rgb.save(buf, format="JPEG", quality=quality, optimize=True)
        candidate = buf.getvalue()
        if len(candidate) <= max_bytes:
            encoded = candidate
            break
    if encoded is None:
        return None, "preview_size_limit_exceeded"

    return (
        {
            "original_mime_type": orig_mime,
            "original_width": int(orig_width),
            "original_height": int(orig_height),
            "preview_mime_type": "image/jpeg",
            "preview_width": int(prev_width),
            "preview_height": int(prev_height),
            "preview_bytes": len(encoded),
            "static_preview": is_animated,
            "data_b64": base64.b64encode(encoded).decode("ascii"),
        },
        None,
    )


async def render_artifact_previews(
    plugin: Any,
    record: GenerationTask,
    target_indices: list[int],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate bounded visual previews for selected artifacts in a worker thread."""
    artifacts = record.artifacts
    roots = allowed_artifact_roots(plugin)
    selected = [
        (
            idx,
            artifacts[idx - 1],
            artifact_delivery_state(record, artifacts[idx - 1]),
        )
        for idx in target_indices
    ]

    def _run() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        previews: list[dict[str, Any]] = []
        unavailable: list[dict[str, Any]] = []
        remaining_bytes = INSPECT_MAX_TOTAL_PREVIEW_BYTES
        for pos, (idx, artifact, delivery) in enumerate(selected):
            resolved, reason = resolve_artifact_file(artifact.path, roots)
            if resolved is None:
                unavailable.append(
                    {
                        "artifact_id": artifact.artifact_id,
                        "index": idx,
                        "unavailable_reason": reason or "file_removed",
                        "delivery": delivery,
                    }
                )
                continue

            budget = remaining_bytes // (len(selected) - pos)
            if budget < 16_384:
                unavailable.append(
                    {
                        "artifact_id": artifact.artifact_id,
                        "index": idx,
                        "unavailable_reason": "preview_budget_exhausted",
                        "delivery": delivery,
                    }
                )
                continue

            rendered, err_reason = _render_single_preview_sync(
                resolved,
                max_edge=INSPECT_MAX_EDGE,
                max_bytes=budget,
            )
            if rendered is None:
                unavailable.append(
                    {
                        "artifact_id": artifact.artifact_id,
                        "index": idx,
                        "unavailable_reason": err_reason or "file_unreadable",
                        "delivery": delivery,
                    }
                )
                continue

            remaining_bytes -= rendered["preview_bytes"]
            previews.append(
                {
                    "order": len(previews) + 1,
                    "artifact_id": artifact.artifact_id,
                    "index": idx,
                    "delivery": delivery,
                    **rendered,
                }
            )
        return previews, unavailable

    return await asyncio.to_thread(_run)
