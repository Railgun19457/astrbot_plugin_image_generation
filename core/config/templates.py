"""Prompt template helpers for presets and personas."""

from __future__ import annotations

from typing import Any

from astrbot.api import logger

from ..shared.logging import log_prefix
from ..templates.prompts import (
    build_generation_prompt as build_generation_prompt,
)
from ..templates.prompts import (
    extract_templates_from_prompt as extract_templates_from_prompt,
)
from ..templates.prompts import (
    find_named_entry as find_named_entry,
)
from ..templates.prompts import (
    format_template_summary as format_template_summary,
)
from ..templates.prompts import (
    normalize_name_items as normalize_name_items,
)
from ..templates.prompts import (
    normalize_preset_size as normalize_preset_size,
)
from ..templates.prompts import (
    parse_legacy_preset_content as parse_legacy_preset_content,
)
from ..templates.prompts import (
    resolve_named_templates as resolve_named_templates,
)
from ..templates.prompts import (
    template_image_label as template_image_label,
)
from .models import PersonaTemplate, PresetTemplate
from .validator import TEMPLATE_KEY_FIELD

LOG = log_prefix("Config")

# Hidden config flag recording that legacy presets were copied into the template
# config. Remove it together with the legacy ``presets`` list in a later release.
PRESETS_MIGRATED_FIELD = "presets_migrated"


class ConfigTemplateStoreMixin:
    """Mixin for reading and writing preset/persona template config."""

    def _load_presets(
        self,
        presets_config: Any,
        preset_templates_config: Any,
        *,
        migrated: bool,
    ) -> dict[str, PresetTemplate]:
        """Load prompt presets from legacy and template configs.

        Legacy ``名称:提示词`` entries are read only until the one-time migration
        ran. Afterwards the template config is the single source of truth, so a
        preset deleted from the template list is not restored from the legacy
        field. Structured entries win on name conflicts.

        Args:
            presets_config: Legacy preset string list config value.
            preset_templates_config: Structured preset template config value.
            migrated: Whether the legacy list was already migrated.

        Returns:
            Merged preset templates keyed by name.
        """
        presets: dict[str, PresetTemplate] = {}
        if not migrated and isinstance(presets_config, list):
            for preset_str in presets_config:
                if not isinstance(preset_str, str) or ":" not in preset_str:
                    continue
                name, content = preset_str.split(":", 1)
                name = name.strip()
                prompt, aspect_ratio, resolution = parse_legacy_preset_content(content)
                if name and (prompt or aspect_ratio or resolution):
                    presets[name] = PresetTemplate(
                        name=name,
                        prompt=prompt,
                        aspect_ratio=normalize_preset_size(aspect_ratio),
                        resolution=normalize_preset_size(resolution),
                    )

        if isinstance(preset_templates_config, list):
            for item in preset_templates_config:
                if not isinstance(item, dict):
                    continue

                name = str(item.get("preset_name") or item.get("name") or "").strip()
                prompt = str(
                    item.get("preset_prompt") or item.get("prompt") or ""
                ).strip()
                aspect_ratio = str(
                    item.get("preset_aspect_ratio") or item.get("aspect_ratio") or ""
                ).strip()
                resolution = str(
                    item.get("preset_resolution") or item.get("resolution") or ""
                ).strip()
                image = self._parse_file_value(
                    item.get("preset_image")
                    or item.get("image")
                    or item.get("reference_image")
                )
                if name and (
                    prompt or image or aspect_ratio or resolution or item.get("model")
                ):
                    presets[name] = PresetTemplate(
                        name=name,
                        prompt=prompt,
                        aspect_ratio=normalize_preset_size(aspect_ratio),
                        resolution=normalize_preset_size(resolution),
                        model=str(item.get("model") or "").strip(),
                        shortcut_enabled=item.get("shortcut_enabled") is True,
                        shortcut_commands=item.get("shortcut_commands", []),
                        image=image,
                    )
        return presets

    def migrate_legacy_presets(self) -> int:
        """Copy legacy presets into the template config and return the count.

        Runs once: the hidden ``presets_migrated`` flag is set after the first
        pass, so presets deleted from the template list afterwards are not
        restored. Legacy entries stay untouched so a downgrade keeps working,
        and only names without a template entry are copied.

        Returns:
            Number of presets copied into ``preset_templates``.
        """
        prompt_templates_cfg = self._get_writable_prompt_templates_config()
        if prompt_templates_cfg.get(PRESETS_MIGRATED_FIELD):
            return 0

        legacy_presets = prompt_templates_cfg.get("presets")
        raw_templates = prompt_templates_cfg.get("preset_templates")
        # Copy before appending: the config value can be the schema's default
        # list object, which must not be mutated in place.
        templates = list(raw_templates) if isinstance(raw_templates, list) else []
        known_names = {
            str(item.get("preset_name") or item.get("name") or "").strip().lower()
            for item in templates
            if isinstance(item, dict)
        }

        copied = 0
        for preset_str in legacy_presets if isinstance(legacy_presets, list) else []:
            if not isinstance(preset_str, str) or ":" not in preset_str:
                continue
            name, content = preset_str.split(":", 1)
            name = name.strip()
            if not name or name.lower() in known_names:
                continue

            prompt, aspect_ratio, resolution = parse_legacy_preset_content(content)
            if not (prompt or aspect_ratio or resolution):
                continue

            templates.append(
                {
                    TEMPLATE_KEY_FIELD: "preset",
                    "preset_name": name,
                    "preset_prompt": prompt,
                    "preset_aspect_ratio": normalize_preset_size(aspect_ratio),
                    "preset_resolution": normalize_preset_size(resolution),
                    "preset_image": [],
                }
            )
            known_names.add(name.lower())
            copied += 1

        prompt_templates_cfg["preset_templates"] = templates
        prompt_templates_cfg[PRESETS_MIGRATED_FIELD] = True
        self._persist_prompt_templates_config()
        return copied

    def _get_writable_prompt_templates_config(self) -> dict[str, Any]:
        """Return the grouped prompt-template config for command-side updates."""
        target = getattr(self, "_page_settings", self._config)
        value = target.setdefault("prompt_templates", {})
        if isinstance(value, dict):
            return value
        logger.warning(f"{LOG} prompt_templates 配置格式错误，已重置为空对象")
        value = {}
        target["prompt_templates"] = value
        return value

    def _persist_prompt_templates_config(self) -> None:
        """Persist prompt templates to the standalone Page settings store."""
        save_page = getattr(self, "_save_page_settings", None)
        if callable(save_page):
            save_page()
        else:
            self._config.save_config()

    def _save_presets_config(self, presets, prompt_templates_cfg) -> None:
        """Validate a draft, then publish it only after persistence succeeds."""
        from ..model_command import occupied_commands, template_commands

        commands = template_commands(
            presets,
            self.personas,
            set(self.shortcuts) | self.command_aliases,
            prompt_templates_cfg.get("shortcuts_enabled"),
        )
        conflicts = (
            commands.keys() - self.template_commands.keys()
        ) & occupied_commands()
        if conflicts:
            raise ValueError("快捷指令与已有命令冲突：" + ", ".join(sorted(conflicts)))
        prompt_templates_cfg["preset_templates"] = [
            {
                TEMPLATE_KEY_FIELD: "preset",
                "preset_name": preset.name,
                "model": preset.model,
                "shortcut_enabled": preset.shortcut_enabled,
                "shortcut_commands": preset.shortcut_commands,
                "preset_prompt": preset.prompt,
                # Empty means "do not override", which the dashboard select
                # shows as no selection.
                "preset_aspect_ratio": preset.aspect_ratio,
                "preset_resolution": preset.resolution,
                # The file field is stored as a list, matching the dashboard.
                "preset_image": [preset.image] if preset.image else [],
            }
            for preset in presets.values()
        ]
        previous = self._get_writable_prompt_templates_config()
        target = getattr(self, "_page_settings", self._config)
        target["prompt_templates"] = prompt_templates_cfg
        try:
            self._persist_prompt_templates_config()
        except Exception:
            target["prompt_templates"] = previous
            raise
        self._plugin_config.presets = presets
        self.template_commands = commands

    def _load_personas(self, personas_config: Any) -> dict[str, PersonaTemplate]:
        """Load configured persona templates."""
        personas: dict[str, PersonaTemplate] = {}
        if not isinstance(personas_config, list):
            return personas

        for item in personas_config:
            if not isinstance(item, dict):
                continue

            name = str(item.get("persona_name") or item.get("name") or "").strip()
            prompt = str(item.get("persona_prompt") or item.get("prompt") or "").strip()
            raw = (
                item.get("persona_image")
                or item.get("image")
                or item.get("reference_image")
            )
            values = raw if isinstance(raw, list) else [raw]
            images = list(
                dict.fromkeys(
                    ref for value in values if (ref := self._parse_file_value(value))
                )
            )
            image = images[0] if images else ""
            if name and (prompt or image or item.get("model")):
                personas[name] = PersonaTemplate(
                    images=images,
                    name=name,
                    prompt=prompt,
                    image=image,
                    model=str(item.get("model") or "").strip(),
                    shortcut_enabled=item.get("shortcut_enabled") is True,
                    shortcut_commands=item.get("shortcut_commands", []),
                )
        return personas

    def _parse_file_value(self, raw: Any) -> str:
        """Extract the first usable file path or URL from a file config value."""
        if isinstance(raw, str):
            return raw.strip()
        if isinstance(raw, list):
            for item in raw:
                if parsed := self._parse_file_value(item):
                    return parsed
            return ""
        if isinstance(raw, dict):
            for key in ("path", "file", "url", "name"):
                if parsed := self._parse_file_value(raw.get(key)):
                    return parsed
        return ""

    def save_preset_template(
        self,
        *,
        name: str,
        prompt: str,
        aspect_ratio: str = "",
        resolution: str = "",
        image: str = "",
    ) -> None:
        """Save a structured preset template and return nothing."""
        previous = self._plugin_config.presets.get(name)
        presets = self._plugin_config.presets.copy()
        presets[name] = PresetTemplate(
            model=previous.model if previous else "",
            shortcut_enabled=previous.shortcut_enabled if previous else False,
            shortcut_commands=previous.shortcut_commands if previous else [],
            name=name,
            prompt=str(prompt or "").strip(),
            aspect_ratio=normalize_preset_size(aspect_ratio),
            resolution=normalize_preset_size(resolution),
            image=str(image or "").strip(),
        )
        self._save_presets_config(
            presets, self._get_writable_prompt_templates_config().copy()
        )

    def delete_preset(self, name: str) -> bool:
        """Delete a prompt preset and return whether it existed.

        The hidden legacy entry with the same name is removed as well, so the
        preset is not restored if this config is ever opened by an older
        version that still reads the legacy list.
        """
        if name not in self._plugin_config.presets:
            return False
        presets = self._plugin_config.presets.copy()
        del presets[name]

        prompt_templates_cfg = self._get_writable_prompt_templates_config().copy()
        legacy_presets = prompt_templates_cfg.get("presets")
        if isinstance(legacy_presets, list):
            legacy_names = {
                item.split(":", 1)[0].strip().lower()
                for item in legacy_presets
                if isinstance(item, str) and ":" in item
            }
            if name.strip().lower() in legacy_names:
                prompt_templates_cfg["presets"] = [
                    item
                    for item in legacy_presets
                    if not isinstance(item, str)
                    or ":" not in item
                    or item.split(":", 1)[0].strip().lower() != name.strip().lower()
                ]

        self._save_presets_config(presets, prompt_templates_cfg)
        return True


__all__ = (
    "PRESETS_MIGRATED_FIELD",
    "ConfigTemplateStoreMixin",
    "build_generation_prompt",
    "extract_templates_from_prompt",
    "find_named_entry",
    "format_template_summary",
    "normalize_name_items",
    "normalize_preset_size",
    "resolve_named_templates",
    "template_image_label",
)
