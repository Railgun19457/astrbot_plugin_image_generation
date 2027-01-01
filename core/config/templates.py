"""Prompt template helpers for presets and personas."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from astrbot.api import logger

from ..shared.logging import log_prefix
from ..templates.prompts import (
    normalize_preset_size,
)
from .models import PersonaTemplate, PresetTemplate

LOG = log_prefix("Config")


class ConfigTemplateStoreMixin:
    """Mixin for reading and writing preset/persona template config."""

    def _load_presets(self, preset_templates_config: Any) -> dict[str, PresetTemplate]:
        presets: dict[str, PresetTemplate] = {}
        if isinstance(preset_templates_config, list):
            for item in preset_templates_config:
                if not isinstance(item, dict):
                    continue

                name = str(item.get("name") or "").strip()
                prompt = str(item.get("prompt") or "").strip()
                aspect_ratio = str(item.get("aspect_ratio") or "").strip()
                resolution = str(item.get("resolution") or "").strip()
                image = self._parse_file_value(item.get("image"))
                if name and (
                    prompt
                    or image
                    or aspect_ratio
                    or resolution
                    or item.get("model")
                    or item.get("negative_prompt") is not None
                    or item.get("parameters")
                ):
                    presets[name] = PresetTemplate(
                        name=name,
                        prompt=prompt,
                        negative_prompt=item.get("negative_prompt"),
                        parameters=item.get("parameters", {}),
                        aspect_ratio=normalize_preset_size(aspect_ratio),
                        resolution=normalize_preset_size(resolution),
                        model=str(item.get("model") or "").strip(),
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
        options = {
            row["name"]: row["auto_shortcut"]
            for row in prompt_templates_cfg.get("preset_templates", [])
            if row.get("name") and "auto_shortcut" in row
        }
        prompt_templates_cfg["preset_templates"] = [
            {
                "name": preset.name,
                **(
                    {"auto_shortcut": options[preset.name]}
                    if preset.name in options
                    else {}
                ),
                "model": preset.model,
                "prompt": preset.prompt,
                "negative_prompt": preset.negative_prompt,
                "parameters": preset.parameters,
                # Empty means "do not override", which the dashboard select
                # shows as no selection.
                "aspect_ratio": preset.aspect_ratio,
                "resolution": preset.resolution,
                # The file field is stored as a list, matching the dashboard.
                "image": [preset.image] if preset.image else [],
            }
            for preset in presets.values()
        ]
        index, commands, warnings = self._compile_commands(
            {**self._page_settings, "prompt_templates": prompt_templates_cfg},
            self.catalog,
            presets,
            self.personas,
        )
        previous = self._get_writable_prompt_templates_config()
        target = getattr(self, "_page_settings", self._config)
        target["prompt_templates"] = prompt_templates_cfg
        try:
            self._persist_prompt_templates_config()
        except Exception:
            target["prompt_templates"] = previous
            raise
        self._plugin_config.presets = presets
        self.command_index, self.shortcuts, self.shortcut_warnings = (
            index,
            commands,
            warnings,
        )

    def _load_personas(self, personas_config: Any) -> dict[str, PersonaTemplate]:
        """Load configured persona templates."""
        personas: dict[str, PersonaTemplate] = {}
        if not isinstance(personas_config, list):
            return personas

        for item in personas_config:
            if not isinstance(item, dict):
                continue

            name = str(item.get("name") or "").strip()
            prompt = str(item.get("prompt") or "").strip()
            raw = item.get("image")
            values = raw if isinstance(raw, list) else [raw]
            images = list(
                dict.fromkeys(
                    ref for value in values if (ref := self._parse_file_value(value))
                )
            )
            image = images[0] if images else ""
            if name and (
                prompt
                or image
                or item.get("model")
                or item.get("negative_prompt") is not None
                or item.get("parameters")
            ):
                personas[name] = PersonaTemplate(
                    images=images,
                    name=name,
                    prompt=prompt,
                    negative_prompt=item.get("negative_prompt"),
                    parameters=item.get("parameters", {}),
                    image=image,
                    model=str(item.get("model") or "").strip(),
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
        aspect_ratio: str | None = None,
        resolution: str | None = None,
        image: str | None = None,
    ) -> None:
        """Save a structured preset template and return nothing."""
        presets = self._plugin_config.presets.copy()
        previous = presets.get(name) or PresetTemplate(name=name, prompt="")
        presets[name] = replace(
            previous,
            prompt=prompt.strip(),
            aspect_ratio=previous.aspect_ratio
            if aspect_ratio is None
            else normalize_preset_size(aspect_ratio),
            resolution=previous.resolution
            if resolution is None
            else normalize_preset_size(resolution),
            image=previous.image if image is None else image.strip(),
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
