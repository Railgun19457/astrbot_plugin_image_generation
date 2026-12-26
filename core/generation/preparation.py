"""Shared preparation before any reference download or queue reservation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..tasks.models import GenerationTaskCreationError
from ..templates.prompts import (
    build_generation_prompt,
    extract_templates_from_prompt,
    normalize_name_items,
    resolve_named_templates,
)

if TYPE_CHECKING:
    from ..config.manager import ConfigManager


async def check_admission(
    plugin,
    scope,
    prompt,
    count,
    *,
    is_admin=False,
    event=None,
    sender_id="",
    group_id="",
):
    """Recheck quota at reservation time after asynchronous work."""
    if scope:
        denied = plugin.usage_manager.check_rate_limit(
            scope,
            is_admin=is_admin,
            requested_count=count,
            sender_id=event.get_sender_id() if event else str(sender_id or "").strip(),
            group_id=event.get_group_id() if event else str(group_id or "").strip(),
            message_type=event.get_message_type() if event else None,
        )
        if isinstance(denied, str):
            raise GenerationTaskCreationError("rate_limited", denied)
    allowed, reason = await plugin.safety_auditor.audit_prompt(prompt, scope)
    if not allowed:
        raise GenerationTaskCreationError(
            "prompt_blocked", f"提示词审核未通过: {reason}"
        )
    rejection = plugin.task_manager.get_generation_queue_rejection()
    if rejection:
        raise GenerationTaskCreationError(*rejection)


def prepare_prompt(
    config_manager: ConfigManager,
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
    template_images.extend(persona_images)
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
