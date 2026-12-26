"""Prompt template helpers for presets and personas."""

from __future__ import annotations

import json
from typing import Any

from ..config.models import PersonaTemplate, PresetTemplate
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


def _ascii_token_boundary_ok(text: str, start: int, end: int) -> bool:
    """Return whether an ASCII template name sits on a token boundary.

    CJK names are matched as substrings. ASCII names must not match inside a
    longer ASCII word, so ``cat`` does not match ``category``.
    """
    name = text[start:end]
    if not name.isascii():
        return True
    glued_to_previous = (
        start > 0
        and text[start - 1].isascii()
        and text[start - 1].isalnum()
        and name[0].isalnum()
    )
    glued_to_next = (
        end < len(text)
        and text[end].isascii()
        and text[end].isalnum()
        and name[-1].isalnum()
    )
    return not glued_to_previous and not glued_to_next


def extract_templates_from_prompt(
    prompt: str,
    presets: dict[str, PresetTemplate],
    personas: dict[str, PersonaTemplate],
    *,
    aspect_ratio: str,
    resolution: str,
    skip_names: list[str] | None = None,
) -> tuple[
    str,
    str,
    str,
    list[str],
    list[str],
    list[str],
    list[str],
    list[tuple[str, str]],
]:
    """Match configured preset/persona names anywhere in prompt text.

    Longer names win at the same position. Each template is applied at most
    once. Scanning is linear in prompt length times template count and stays
    cheap for typical plugin-scale lists.

    Args:
        prompt: User-provided prompt that may contain template names.
        presets: Configured preset templates.
        personas: Configured persona templates.
        aspect_ratio: Current aspect ratio, updated by preset templates.
        resolution: Current resolution, updated by preset templates.
        skip_names: Template names already applied by explicit parameters.

    Returns:
        Remaining extra prompt, aspect ratio, resolution, preset prompt
        fragments, persona prompt fragments, matched preset names, matched
        persona names, and template reference images in scan order.
    """
    extra_source = str(prompt or "").strip()
    empty: tuple[
        str,
        str,
        str,
        list[str],
        list[str],
        list[str],
        list[str],
        list[tuple[str, str]],
    ] = ("", aspect_ratio, resolution, [], [], [], [], [])
    if not extra_source:
        return empty

    needles: dict[str, tuple[str, str]] = {}
    for name in personas:
        key = name.strip().lower()
        if key:
            needles[key] = ("persona", name)
    for name in presets:
        key = name.strip().lower()
        if key:
            needles[key] = ("preset", name)
    ordered_needles = sorted(
        ((key, kind, original) for key, (kind, original) in needles.items()),
        key=lambda item: (-len(item[0]), item[0]),
    )
    if not ordered_needles:
        return extra_source, aspect_ratio, resolution, [], [], [], [], []

    skip = {name.strip().lower() for name in skip_names or [] if str(name).strip()}
    lowered = extra_source.lower()
    preset_prompts: list[str] = []
    persona_prompts: list[str] = []
    matched_presets: list[str] = []
    matched_personas: list[str] = []
    template_images: list[tuple[str, str]] = []
    ratio_from_preset = False
    resolution_from_preset = False
    leftover_chars: list[str] = []
    index = 0
    length = len(extra_source)
    while index < length:
        found: tuple[str, str, int] | None = None
        for key, kind, original in ordered_needles:
            end = index + len(key)
            if end > length or lowered[index:end] != key:
                continue
            if not _ascii_token_boundary_ok(extra_source, index, end):
                continue
            found = (kind, original, end)
            break
        if found is None:
            leftover_chars.append(extra_source[index])
            index += 1
            continue

        kind, original, end = found
        if original.lower() in skip:
            index = end
            continue
        skip.add(original.lower())
        if kind == "preset":
            preset = presets[original]
            if preset_prompt := preset.prompt.strip():
                preset_prompts.append(preset_prompt)
            if not ratio_from_preset and (ratio := preset.aspect_ratio.strip()):
                aspect_ratio = ratio
                ratio_from_preset = True
            if not resolution_from_preset and (size := preset.resolution.strip()):
                resolution = size
                resolution_from_preset = True
            if preset.image:
                template_images.append(
                    (template_image_label("preset", original), preset.image)
                )
            matched_presets.append(original)
        else:
            persona = personas[original]
            persona_prompt = persona.prompt.strip()
            if persona_prompt:
                persona_prompts.append(persona_prompt)
            template_images.extend(
                (template_image_label("persona", original), image)
                for image in persona.references
            )
            matched_personas.append(original)
        index = end

    extra = extra_source
    if matched_presets or matched_personas:
        extra = " ".join("".join(leftover_chars).split())
    return (
        extra,
        aspect_ratio,
        resolution,
        preset_prompts,
        persona_prompts,
        matched_presets,
        matched_personas,
        template_images,
    )


def parse_legacy_preset_content(content: Any) -> tuple[str, str, str]:
    """Parse legacy ``名称:内容`` preset content into structured fields.

    Only the hidden legacy preset list uses this format; every other entry
    point writes structured preset fields directly.

    Args:
        content: Legacy preset content, either a plain prompt or a JSON object
            with ``prompt``, ``aspect_ratio`` and ``resolution`` fields.

    Returns:
        Prompt text, aspect ratio, and resolution. Unparsable JSON keeps the
        raw content as the prompt so no preset is silently dropped.
    """
    raw_content = str(content or "").strip()
    if not raw_content.startswith("{"):
        return raw_content, "", ""

    try:
        preset_data = json.loads(raw_content)
    except json.JSONDecodeError:
        return raw_content, "", ""

    if not isinstance(preset_data, dict):
        return raw_content, "", ""

    return (
        str(preset_data.get("prompt", "") or "").strip(),
        str(preset_data.get("aspect_ratio", "") or "").strip(),
        str(preset_data.get("resolution", "") or "").strip(),
    )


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
