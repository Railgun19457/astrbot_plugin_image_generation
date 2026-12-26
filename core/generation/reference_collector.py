"""Compatibility exports for existing integrations."""

from ..references.collector import (
    ContextReferenceImageNotFoundError,
    collect_command_reference_images,
    collect_reference_images_from_templates,
    collect_tool_reference_images,
    deduplicate_reference_images,
    download_reference_images,
    ensure_image_data,
    extract_latest_user_context_images,
    image_reference_from_part,
    normalize_string_items,
)

__all__ = (
    "ContextReferenceImageNotFoundError",
    "collect_command_reference_images",
    "collect_reference_images_from_templates",
    "collect_tool_reference_images",
    "deduplicate_reference_images",
    "download_reference_images",
    "ensure_image_data",
    "extract_latest_user_context_images",
    "image_reference_from_part",
    "normalize_string_items",
)
