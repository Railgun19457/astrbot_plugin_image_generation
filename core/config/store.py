"""Standalone persistent storage for Dashboard Page-managed plugin settings."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from ..shared.atomic import write_atomic
from .schema import PAGE_CONFIG_KEYS, SETTINGS_VERSION, default_page_settings
from .validator import normalize_settings, validate_settings


def load_provider_templates() -> dict[str, Any]:
    """Return editable copies of the compiled provider schemas."""
    from ..adapters.registry import REGISTRY

    return {
        key.value: dict(
            copy.deepcopy(item.schema),
            oauth=item.oauth,
            policy=vars(item.policy).copy(),
            dynamic_parameters=item.dynamic_parameters,
            limits=vars(item.sizes).copy(),
        )
        for key, item in REGISTRY.items()
    }


class PageSettingsStore:
    """Atomic JSON file store for Dashboard Page-managed plugin settings."""

    def __init__(self, file_path: Path) -> None:
        """Initialize the settings store bound to `file_path`.

        Args:
            file_path: Target JSON path inside the plugin data directory.
        """
        self.file_path = file_path
        self.data: dict[str, Any] = default_page_settings()

    def exists(self) -> bool:
        """Return whether the standalone settings file already exists."""
        return self.file_path.is_file()

    def load(self) -> dict[str, Any]:
        if not self.exists():
            self.save()
        loaded = json.loads(self.file_path.read_text(encoding="utf-8-sig"))
        if loaded.pop("schema_version", None) != SETTINGS_VERSION:
            raise ValueError("配置需要迁移或版本过高")

        self.data = normalize_settings(loaded)
        return self.data

    def save(self, candidate=None) -> None:
        """Persist current Page-managed settings atomically to disk."""

        data = self.data if candidate is None else candidate
        validate_settings(data)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(
            {**data, "schema_version": SETTINGS_VERSION},
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
        write_atomic(self.file_path, (content + "\n").encode())
        self.data = data


__all__ = (
    "PAGE_CONFIG_KEYS",
    "SETTINGS_VERSION",
    "PageSettingsStore",
    "default_page_settings",
    "load_provider_templates",
)
