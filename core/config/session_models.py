"""Persistence store for per-session image generation model overrides."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from astrbot.api import logger

from ..shared.atomic import write_atomic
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

    def save(self, models: dict[str, str] | None = None) -> None:
        """Atomically persist the current session model mapping to disk."""
        models = self._models if models is None else models
        payload: dict[str, Any] = {
            "version": 1,
            "updated_at": datetime.now().isoformat(),
            "sessions": dict(sorted(models.items())),
        }
        self._storage_file.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(
            self._storage_file,
            json.dumps(payload, ensure_ascii=False, indent=2).encode(),
        )
        self._models = models.copy()

    @property
    def _journal(self):
        return self._storage_file.with_suffix(".json.pending")

    def begin_update(self, settings_path):
        """The atomic replacement of settings.json commits a two-file edit."""
        if self._journal.exists():
            raise RuntimeError("上一次配置提交尚未恢复，请重新加载插件")
        data = {
            "before": self.all(),
            "settings": hashlib.sha256(settings_path.read_bytes()).hexdigest(),
        }
        write_atomic(self._journal, json.dumps(data, ensure_ascii=False).encode())

    def finish_update(self):
        self._journal.unlink(missing_ok=True)

    def recover_update(self, settings_path):
        if not self._journal.exists():
            return
        data = json.loads(self._journal.read_bytes())
        if hashlib.sha256(settings_path.read_bytes()).hexdigest() == data["settings"]:
            self.replace_all(data["before"])
        self.finish_update()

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
        self.save({**self._models, umo: normalized_model})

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
        candidate = self.all()
        del candidate[umo]
        self.save(candidate)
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
        self.save(normalized)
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
        candidate = self.all()
        for umo in stale:
            del candidate[umo]
        self.save(candidate)
        return len(stale)

    def all(self) -> dict[str, str]:
        """Return a copy of all configured session model overrides."""
        return dict(self._models)
