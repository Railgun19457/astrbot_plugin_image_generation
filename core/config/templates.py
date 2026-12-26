"""Prompt template helpers for presets and personas."""

from __future__ import annotations

from typing import Any

from astrbot.api import logger

from ..shared.logging import log_prefix
from ..templates.prompts import (
    normalize_preset_size,
)
from .models import PersonaTemplate, PresetTemplate
from .validator import TEMPLATE_KEY_FIELD

LOG = log_prefix("Config")


class ConfigTemplateStoreMixin:
    """Mixin for reading and writing preset/persona template config."""

    def _load_presets(self, preset_templates_config: Any) -> dict[str, PresetTemplate]:
        presets: dict[str, PresetTemplate] = {}
        if isinstance(preset_templates_config, list):
            for item in preset_templates_config:
                if not isinstance(item, dict):
                    continue

                name = str(item.get("preset_name") or "").strip()
                prompt = str(item.get("preset_prompt") or "").strip()
                aspect_ratio = str(item.get("preset_aspect_ratio") or "").strip()
                resolution = str(item.get("preset_resolution") or "").strip()
                image = self._parse_file_value(item.get("preset_image"))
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

            name = str(item.get("persona_name") or "").strip()
            prompt = str(item.get("persona_prompt") or "").strip()
            raw = item.get("persona_image")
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
        """Delete a prompt preset and return whether it existed."""
        if name not in self._plugin_config.presets:
            return False
        presets = self._plugin_config.presets.copy()
        del presets[name]

        prompt_templates_cfg = self._get_writable_prompt_templates_config().copy()
        self._save_presets_config(presets, prompt_templates_cfg)
        return True
