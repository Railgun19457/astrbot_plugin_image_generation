"""Prompt template helpers for presets and personas."""

from __future__ import annotations

from typing import Any

from ..references.collector import normalize_string_items
from ..shared.constants import UNSPECIFIED_OPTION
from ..shared.logging import log_prefix

LOG = log_prefix("Config")


def normalize_preset_size(value: Any) -> str:
    """Return a preset size value, mapping the unset option to an empty string.

    The config uses the ``不指定`` dropdown option for "do not override"; the
    runtime model keeps an empty string for the same state.

    Args:
        value: Raw aspect ratio or resolution from config or tool arguments.

    Returns:
        The value itself, or an empty string when it means "unspecified".
    """
    text = str(value or "").strip()
    return "" if text == UNSPECIFIED_OPTION else text


def build_generation_prompt(
    *,
    preset_prompts: list[str] | None = None,
    persona_prompts: list[str] | None = None,
    extra_prompt: str = "",
) -> str:
    """Build a structured generation prompt from multiple sources.

    Args:
        preset_prompts: Prompt fragments from matched presets.
        persona_prompts: Prompt fragments from matched personas.
        extra_prompt: User-provided prompt for the current request.

    Returns:
        Original text for single-source prompts, otherwise a lightweight
        sectioned prompt that keeps source intent clear for the model.
    """
    preset_parts = [part.strip() for part in preset_prompts or [] if part.strip()]
    persona_parts = [part.strip() for part in persona_prompts or [] if part.strip()]
    extra_text = str(extra_prompt or "").strip()

    sections: list[tuple[str, list[str]]] = []
    if persona_parts:
        sections.append(("人物设定", persona_parts))
    if preset_parts:
        sections.append(("预设提示词", preset_parts))
    if extra_text:
        sections.append(("附加提示词", [extra_text]))

    if not sections:
        return ""
    if len(sections) == 1 and len(sections[0][1]) == 1:
        return sections[0][1][0]

    blocks: list[str] = []
    for title, parts in sections:
        blocks.append(f"[{title}]\n" + "\n".join(parts))
    return "\n\n".join(blocks).strip()


def normalize_name_items(raw: Any) -> list[str]:
    """Normalize one or many preset/persona names from tool arguments."""
    names: list[str] = []
    seen: set[str] = set()
    for item in normalize_string_items(raw):
        for name in item.split():
            normalized = name.strip()
            if not normalized:
                continue
            lowered = normalized.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            names.append(normalized)
    return names


def find_named_entry(entries: dict[str, Any], token: str) -> str | None:
    """Find an entry by exact or case-insensitive name."""
    if token in entries:
        return token
    lowered_token = token.lower()
    for name in entries:
        if name.lower() == lowered_token:
            return name
    return None


def template_image_label(kind: str, name: str) -> str:
    """Return a readable label for a template reference image."""
    return f"{'人设' if kind == 'persona' else '预设'}「{name}」"


def resolve_named_templates(
    names: list[str],
    entries: dict[str, Any],
    *,
    kind: str,
    aspect_ratio: str,
    resolution: str,
) -> tuple[list[str], str, str, list[str], list[tuple[str, str]], str | None]:
    """Resolve one kind of explicit template name.

    Args:
        names: Names already split and ordered by the caller.
        entries: Preset or persona templates for ``kind``.
        kind: ``preset`` or ``persona``.
        aspect_ratio: Current aspect ratio, updated by preset templates.
        resolution: Current resolution, updated by preset templates.

    Returns:
        Prompt fragments, aspect ratio, resolution, matched names, template
        reference images, and a plain missing-name error. Persona resolution
        leaves ratio and resolution unchanged, and the first preset that
        declares a size wins.
    """
    prompts: list[str] = []
    matched_names: list[str] = []
    template_images: list[tuple[str, str]] = []
    ratio_from_preset = False
    resolution_from_preset = False
    label = "人设" if kind == "persona" else "预设"

    for name in names:
        matched_name = find_named_entry(entries, name)
        if not matched_name:
            return [], aspect_ratio, resolution, [], [], f"{label}不存在: {name}"

        template = entries[matched_name]
        if template_prompt := str(getattr(template, "prompt", "") or "").strip():
            prompts.append(template_prompt)
        if kind == "preset":
            if not ratio_from_preset and (
                ratio := str(getattr(template, "aspect_ratio", "") or "").strip()
            ):
                aspect_ratio = ratio
                ratio_from_preset = True
            if not resolution_from_preset and (
                size := str(getattr(template, "resolution", "") or "").strip()
            ):
                resolution = size
                resolution_from_preset = True
        if kind == "persona":
            template_images.extend(
                (template_image_label(kind, matched_name), image)
                for image in template.references
            )
        elif image := str(getattr(template, "image", "") or "").strip():
            template_images.append((template_image_label(kind, matched_name), image))
        matched_names.append(matched_name)

    return prompts, aspect_ratio, resolution, matched_names, template_images, None


def format_template_summary(
    matched_presets: list[str],
    matched_personas: list[str],
) -> tuple[str | None, str]:
    """Format matched preset/persona names for task metadata."""
    if matched_presets and matched_personas:
        return (
            "；".join(
                (
                    f"预设: {'、'.join(matched_presets)}",
                    f"人设: {'、'.join(matched_personas)}",
                )
            ),
            "预设/人设",
        )
    if matched_presets:
        return "、".join(matched_presets), "预设"
    if matched_personas:
        return "、".join(matched_personas), "人设"
    return None, "预设"
