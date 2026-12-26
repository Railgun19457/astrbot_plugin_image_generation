"""Standalone persistent storage for Dashboard Page-managed plugin settings."""

from __future__ import annotations

import copy
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from astrbot.api import logger

from ..shared.constants import (
    DEFAULT_ASPECT_RATIO,
    DEFAULT_AUDIT_MAX_RETRY_ATTEMPTS,
    DEFAULT_DAILY_LIMIT_COUNT,
    DEFAULT_ENABLE_CROSS_CHANNEL_RETRY,
    DEFAULT_ENABLE_FALLBACK_MODELS,
    DEFAULT_ENABLE_GENERATION_TASK_HISTORY,
    DEFAULT_ENABLED_LLM_TOOLS,
    DEFAULT_GENERATION_IMAGE_COUNT,
    DEFAULT_GENERATION_TASK_HISTORY_LIMIT,
    DEFAULT_GENERATION_TASK_HISTORY_RETENTION_DAYS,
    DEFAULT_IMAGE_AUDIT_PROMPT,
    DEFAULT_MAX_CONCURRENT_TASKS,
    DEFAULT_MAX_GENERATION_IMAGE_COUNT,
    DEFAULT_MAX_IMAGE_SIZE_MB,
    DEFAULT_MAX_IMAGES_PER_MESSAGE,
    DEFAULT_MAX_QUEUED_GENERATION_TASKS,
    DEFAULT_MAX_RETRY_ATTEMPTS,
    DEFAULT_MAX_RUNNING_GENERATION_TASKS,
    DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS,
    DEFAULT_NON_RETRYABLE_STATUS_CODES,
    DEFAULT_PERSIST_GENERATED_IMAGES,
    DEFAULT_PERSISTED_IMAGE_LIMIT,
    DEFAULT_PROMPT_AUDIT_PROMPT,
    DEFAULT_RATE_LIMIT_SECONDS,
    DEFAULT_RESOLUTION,
    DEFAULT_RESULT_INFO_ITEMS,
    DEFAULT_RESUME_TASK_MAX_AGE_MINUTES,
    DEFAULT_RESUME_TASKS_ON_RELOAD,
    DEFAULT_TIMEOUT,
)
from ..shared.logging import log_prefix, safe_log_text
from .models import GenerationSettings, UsageSettings

LOG = log_prefix("Config")

LEGACY_PANEL_KEYS = ("enable_llm_tool", "generation_task_history")

PAGE_CONFIG_KEYS: tuple[str, ...] = (
    "api_providers",
    "generation",
    "generation_runtime",
    "user_limits",
    "safety_audit",
    "prompt_templates",
    "model_routing",
    *LEGACY_PANEL_KEYS,
)
"""Top-level keys owned by the plugin's standalone settings store."""

PROVIDER_TEMPLATES_PATH = Path(__file__).with_name("provider_templates.json")


@lru_cache(maxsize=1)
def _load_provider_templates_cached() -> dict[str, Any]:
    """Read provider template metadata from disk once."""
    try:
        raw = json.loads(PROVIDER_TEMPLATES_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except (OSError, json.JSONDecodeError):
        logger.exception(f"{LOG} 读取供应商模板元数据失败")
    return {}


def load_provider_templates() -> dict[str, Any]:
    """Return a deep copy of all provider template definitions.

    Returns:
        Mapping of template key (e.g. ``gemini``, ``openai``) to template
        metadata used by the Dashboard Page editor and config validator.
    """
    return copy.deepcopy(_load_provider_templates_cached())


def default_page_settings() -> dict[str, Any]:
    """Build a fresh default dictionary for all Page-managed config sections.

    Returns:
        Default Page-managed settings mapping.
    """
    return {
        "enable_llm_tool": list(DEFAULT_ENABLED_LLM_TOOLS),
        "api_providers": [],
        "generation": {
            "agent_delivery": False,
            "model": "",
            "default_image_count": DEFAULT_GENERATION_IMAGE_COUNT,
            "max_image_count": DEFAULT_MAX_GENERATION_IMAGE_COUNT,
            "max_images_per_message": DEFAULT_MAX_IMAGES_PER_MESSAGE,
            "default_aspect_ratio": DEFAULT_ASPECT_RATIO,
            "default_resolution": DEFAULT_RESOLUTION,
            "result_info_items": list(DEFAULT_RESULT_INFO_ITEMS),
            "start_task_message_template": GenerationSettings.start_task_message_template,
        },
        "generation_runtime": {
            "timeout": DEFAULT_TIMEOUT,
            "max_retry_attempts": DEFAULT_MAX_RETRY_ATTEMPTS,
            "debug_request_logging": False,
            "show_user_error_details": False,
            "non_retryable_status_codes": list(DEFAULT_NON_RETRYABLE_STATUS_CODES),
            "non_retryable_error_keywords": list(DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS),
            "max_concurrent_tasks": DEFAULT_MAX_CONCURRENT_TASKS,
            "max_running_generation_tasks": DEFAULT_MAX_RUNNING_GENERATION_TASKS,
            "max_queued_generation_tasks": DEFAULT_MAX_QUEUED_GENERATION_TASKS,
        },
        "user_limits": {
            "umo_blacklist": [],
            "admin_bypass_limits": True,
            "umo_whitelist": [],
            "blacklist_block_message": UsageSettings.blacklist_block_message,
            "rate_limit_seconds": DEFAULT_RATE_LIMIT_SECONDS,
            "max_image_size_mb": DEFAULT_MAX_IMAGE_SIZE_MB,
            "enable_group_daily_limit": False,
            "group_daily_limit_count": DEFAULT_DAILY_LIMIT_COUNT,
            "enable_user_daily_limit": False,
            "share_user_daily_limit_across_sessions": False,
            "user_daily_limit_count": DEFAULT_DAILY_LIMIT_COUNT,
        },
        "safety_audit": {
            "umo_whitelist": [],
            "prompt_audit": {
                "blocked_words": [],
                "enable_ai_audit": False,
                "ai_provider_id": "",
                "max_retry_attempts": DEFAULT_AUDIT_MAX_RETRY_ATTEMPTS,
                "ai_prompt": DEFAULT_PROMPT_AUDIT_PROMPT,
            },
            "image_audit": {
                "enable_ai_audit": False,
                "ai_provider_id": "",
                "max_retry_attempts": DEFAULT_AUDIT_MAX_RETRY_ATTEMPTS,
                "ai_prompt": DEFAULT_IMAGE_AUDIT_PROMPT,
            },
        },
        "prompt_templates": {
            "prompt_body_template_match": [],
            "preset_templates": [],
            "personas": [],
        },
        "generation_task_history": {
            "enable_generation_task_history": DEFAULT_ENABLE_GENERATION_TASK_HISTORY,
            "generation_task_history_limit": DEFAULT_GENERATION_TASK_HISTORY_LIMIT,
            "generation_task_history_retention_days": DEFAULT_GENERATION_TASK_HISTORY_RETENTION_DAYS,
            "persist_generated_images": DEFAULT_PERSIST_GENERATED_IMAGES,
            "persisted_image_limit": DEFAULT_PERSISTED_IMAGE_LIMIT,
            "resume_tasks_on_reload": DEFAULT_RESUME_TASKS_ON_RELOAD,
            "resume_task_max_age_minutes": DEFAULT_RESUME_TASK_MAX_AGE_MINUTES,
        },
        "model_routing": {
            "command_aliases": [],
            "auto_route": False,
            "same_model_sources": [],
            "prefer_session": True,
            "show_route": False,
            "enable_cross_channel_retry": DEFAULT_ENABLE_CROSS_CHANNEL_RETRY,
            "enable_fallback_models": DEFAULT_ENABLE_FALLBACK_MODELS,
            "fallback_models": [],
            "model_order": [],
            "model_fallbacks": [],
        },
    }


def _merge_defaults(
    defaults: dict[str, Any], current: dict[str, Any]
) -> dict[str, Any]:
    """Recursively fill missing default keys without dropping user keys."""
    merged = copy.deepcopy(current)
    for key, default_value in defaults.items():
        if key not in merged or merged[key] is None:
            merged[key] = copy.deepcopy(default_value)
        elif isinstance(default_value, dict) and isinstance(merged[key], dict):
            merged[key] = _merge_defaults(default_value, merged[key])
    return merged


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

    def load_or_migrate(
        self,
        legacy_config: dict[str, Any],
    ) -> dict[str, Any]:
        """Load Page settings and migrate available native settings for missing sections."""
        existing = self.exists()
        loaded: dict[str, Any] = {}
        if existing:
            try:
                loaded = json.loads(self.file_path.read_text(encoding="utf-8-sig"))
                if not isinstance(loaded, dict):
                    raise TypeError("配置必须是 JSON 对象")
            except (OSError, ValueError, TypeError) as exc:
                logger.warning(
                    f"{LOG} 读取独立配置文件失败，将按默认值恢复: {safe_log_text(exc, 160)}"
                )
                self.data = default_page_settings()
                return self.data

        keys = PAGE_CONFIG_KEYS
        if existing:
            keys = (
                LEGACY_PANEL_KEYS
                if any(loaded.get(key) is None for key in LEGACY_PANEL_KEYS)
                else ()
            )
        migrated = False
        for key in keys:
            current = loaded.get(key)
            value = legacy_config.get(key)
            if (
                key == "generation_task_history"
                and isinstance(current, dict)
                and isinstance(value, dict)
            ):
                loaded[key] = _merge_defaults(value, current)
                migrated |= loaded[key] != current
                continue
            if current is not None:
                continue
            if isinstance(value, (dict, list)) or (
                key == "enable_llm_tool" and isinstance(value, bool)
            ):
                loaded[key] = value
                migrated = True

        self.data = _merge_defaults(default_page_settings(), loaded)
        if migrated or not existing:
            self.save()
        if migrated:
            logger.info(f"{LOG} 已将旧版配置迁移至 {self.file_path.name}")
        return self.data

    def save(self) -> None:
        """Persist current Page-managed settings atomically to disk."""
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.file_path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp_path, self.file_path)


__all__ = (
    "PAGE_CONFIG_KEYS",
    "PageSettingsStore",
    "default_page_settings",
    "load_provider_templates",
)
