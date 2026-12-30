"""Current settings format, defaults and section names."""

from typing import Any

from ..adapters.retry import RETRY_KINDS, SWITCH_KINDS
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
from .models import GenerationSettings, UsageSettings

SETTINGS_VERSION = 1


def default_page_settings() -> dict[str, Any]:
    """Build a fresh default dictionary for all Page-managed config sections.

    Returns:
        Default Page-managed settings mapping.
    """
    return {
        "enable_llm_tool": list(DEFAULT_ENABLED_LLM_TOOLS),
        "models": {},
        "api_providers": [],
        "generation": {
            "agent_delivery": True,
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
            "debug_request_logging": False,
            "show_user_error_details": False,
            "max_concurrent_tasks": DEFAULT_MAX_CONCURRENT_TASKS,
            "max_running_generation_tasks": DEFAULT_MAX_RUNNING_GENERATION_TASKS,
            "max_queued_generation_tasks": DEFAULT_MAX_QUEUED_GENERATION_TASKS,
        },
        "retry": {
            "interval_ms": 0,
            "failures": list(RETRY_KINDS),
            "max_attempts": DEFAULT_MAX_RETRY_ATTEMPTS,
            "non_retryable_status_codes": list(DEFAULT_NON_RETRYABLE_STATUS_CODES),
            "non_retryable_error_keywords": list(DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS),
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
            "preset_templates": [],
            "personas": [],
        },
        "history": {
            "enabled": DEFAULT_ENABLE_GENERATION_TASK_HISTORY,
            "limit": DEFAULT_GENERATION_TASK_HISTORY_LIMIT,
            "retention_days": DEFAULT_GENERATION_TASK_HISTORY_RETENTION_DAYS,
            "persist_generated_images": DEFAULT_PERSIST_GENERATED_IMAGES,
            "persisted_image_limit": DEFAULT_PERSISTED_IMAGE_LIMIT,
            "resume_tasks_on_reload": DEFAULT_RESUME_TASKS_ON_RELOAD,
            "resume_task_max_age_minutes": DEFAULT_RESUME_TASK_MAX_AGE_MINUTES,
        },
        "auto_shortcuts": {"presets": False, "personas": False, "models": False},
        "shortcuts": [],
        "routing": {"default_model": "", "routes": {}},
        "failover": {
            "max_attempts": 0,
            "cross_channel": {
                "enabled": DEFAULT_ENABLE_CROSS_CHANNEL_RETRY,
                "failures": list(SWITCH_KINDS),
            },
            "cross_model": {
                "enabled": DEFAULT_ENABLE_FALLBACK_MODELS,
                "failures": list(SWITCH_KINDS),
                "defaults": [],
                "overrides": {},
            },
        },
    }


PAGE_CONFIG_KEYS = tuple(default_page_settings())
