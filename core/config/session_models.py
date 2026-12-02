"""Persistence store for per-session image generation model overrides."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from astrbot.api import logger

from ..shared.logging import log_prefix

LOG = log_prefix("SessionModels")


class SessionModelStore:
    """Persist UMO-to-model overrides in the plugin data directory."""

    def __init__(self, storage_file: str | Path):
        """Initialize the store and load existing overrides from disk.

        Args:
            storage_file: Path to the JSON file storing session model bindings.
        """
        self._storage_file = Path(storage_file)
        self._models: dict[str, str] = {}
        self.load()

    def load(self) -> dict[str, str]:
        """Load persisted session model overrides from disk.

        Returns:
            A shallow copy of the loaded mapping.
        """
        if not self._storage_file.exists():
            self._models = {}
            return {}
        try:
            with self._storage_file.open(encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception as exc:
            logger.error(f"{LOG} 加载会话模型配置失败: {exc}", exc_info=True)
            self._models = {}
            return {}

        raw_models = (
            payload.get("sessions", payload) if isinstance(payload, dict) else {}
        )
        if not isinstance(raw_models, dict):
            raw_models = {}

        loaded: dict[str, str] = {}
        for raw_umo, raw_model in raw_models.items():
            umo = str(raw_umo or "").strip()
            model = str(raw_model or "").strip()
            if umo and model:
                loaded[umo] = model
        self._models = loaded
        return dict(self._models)

    def save(self) -> None:
        """Atomically persist the current session model mapping to disk."""
        payload: dict[str, Any] = {
            "version": 1,
            "updated_at": datetime.now().isoformat(),
            "sessions": dict(sorted(self._models.items())),
        }
        temp_file = self._storage_file.with_name(f"{self._storage_file.name}.tmp")
        try:
            self._storage_file.parent.mkdir(parents=True, exist_ok=True)
            with temp_file.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
            os.replace(temp_file, self._storage_file)
        except Exception as exc:
            logger.error(f"{LOG} 保存会话模型配置失败: {exc}", exc_info=True)
            if temp_file.exists():
                try:
                    temp_file.unlink()
                except OSError:
                    pass
            raise

    def get(self, unified_msg_origin: str | None) -> str:
        """Return the configured model override for one session, or empty string."""
        umo = str(unified_msg_origin or "").strip()
        if not umo:
            return ""
        return self._models.get(umo, "")

    def set(self, unified_msg_origin: str, model: str) -> None:
        """Bind one session UMO to a model, or remove the binding when empty.

        Args:
            unified_msg_origin: Target session UMO.
            model: Full `provider/model` string; empty removes the override.
        """
        umo = str(unified_msg_origin or "").strip()
        normalized_model = str(model or "").strip()
        if not umo:
            return
        if not normalized_model:
            self.delete(umo)
            return
        if self._models.get(umo) == normalized_model:
            return
        self._models[umo] = normalized_model
        self.save()

    def delete(self, unified_msg_origin: str) -> bool:
        """Remove a session model override if present.

        Args:
            unified_msg_origin: Target session UMO.

        Returns:
            Whether an existing override was removed.
        """
        umo = str(unified_msg_origin or "").strip()
        if not umo or umo not in self._models:
            return False
        del self._models[umo]
        self.save()
        return True

    def replace_all(self, mapping: dict[str, str]) -> dict[str, str]:
        """Replace all session model overrides in one atomic write.

        Args:
            mapping: New UMO-to-model mapping.

        Returns:
            The normalized saved mapping.
        """
        normalized: dict[str, str] = {}
        for raw_umo, raw_model in mapping.items():
            umo = str(raw_umo or "").strip()
            model = str(raw_model or "").strip()
            if umo and model:
                normalized[umo] = model
        self._models = normalized
        self.save()
        return dict(self._models)

    def clear_invalid(self, valid_models: set[str]) -> int:
        """Remove bindings pointing to models that no longer exist.

        Args:
            valid_models: Set of currently available `provider/model` identifiers.

        Returns:
            Number of removed stale bindings.
        """
        stale = [
            umo for umo, model in self._models.items() if model not in valid_models
        ]
        if not stale:
            return 0
        for umo in stale:
            del self._models[umo]
        self.save()
        return len(stale)

    def all(self) -> dict[str, str]:
        """Return a copy of all configured session model overrides."""
        return dict(self._models)
