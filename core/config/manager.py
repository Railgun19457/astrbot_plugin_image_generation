"""Plugin configuration management module."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.core.config.astrbot_config import AstrBotConfig

from ..oauth import CodexOAuthStore
from ..routing.catalog import profiles
from ..shared.constants import (
    ALL_LLM_TOOLS,
    ALL_PROMPT_BODY_TEMPLATE_MATCH_ITEMS,
    ALL_RESULT_INFO_ITEMS,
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
    DEFAULT_MAX_CONCURRENT_TASKS,
    DEFAULT_MAX_GENERATION_IMAGE_COUNT,
    DEFAULT_MAX_IMAGE_SIZE_MB,
    DEFAULT_MAX_IMAGES_PER_MESSAGE,
    DEFAULT_MAX_QUEUED_GENERATION_TASKS,
    DEFAULT_MAX_RUNNING_GENERATION_TASKS,
    DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS,
    DEFAULT_NON_RETRYABLE_STATUS_CODES,
    DEFAULT_PERSIST_GENERATED_IMAGES,
    DEFAULT_PERSISTED_IMAGE_LIMIT,
    DEFAULT_RATE_LIMIT_SECONDS,
    DEFAULT_RESOLUTION,
    DEFAULT_RESULT_INFO_ITEMS,
    DEFAULT_RESUME_TASK_MAX_AGE_MINUTES,
    DEFAULT_RESUME_TASKS_ON_RELOAD,
    LLM_TOOL_IMAGE_GENERATION,
    LLM_TOOL_PRESET_EDIT,
    LLM_TOOL_PRESET_QUERY,
    LLM_TOOL_TASK_MANAGEMENT,
    PROMPT_BODY_MATCH_PERSONA,
    PROMPT_BODY_MATCH_PRESET,
    RESULT_INFO_COUNT,
    RESULT_INFO_DURATION,
    RESULT_INFO_MODEL,
    RESULT_INFO_TASK_ID,
    RESULT_INFO_USAGE,
)
from ..shared.logging import log_prefix, safe_log_text
from ..shared.types import AdapterConfig
from .models import (
    GenerationSettings,
    ImageAuditSettings,
    ModelRoutingSettings,
    PersonaTemplate,
    PluginConfig,
    PresetTemplate,
    PromptAuditSettings,
    SafetyAuditSettings,
    UsageSettings,
)
from .provider_parser import ConfigProviderParserMixin
from .store import (
    PAGE_CONFIG_KEYS,
    PageSettingsStore,
    default_page_settings,
    load_provider_templates,
)
from .templates import PRESETS_MIGRATED_FIELD, ConfigTemplateStoreMixin
from .validator import ConfigValidator

__all__ = (
    "LLM_TOOL_IMAGE_GENERATION",
    "LLM_TOOL_PRESET_EDIT",
    "LLM_TOOL_PRESET_QUERY",
    "LLM_TOOL_TASK_MANAGEMENT",
    "RESULT_INFO_COUNT",
    "RESULT_INFO_DURATION",
    "RESULT_INFO_MODEL",
    "RESULT_INFO_TASK_ID",
    "RESULT_INFO_USAGE",
    "ConfigManager",
    "GenerationSettings",
    "ImageAuditSettings",
    "ModelRoutingSettings",
    "PersonaTemplate",
    "PluginConfig",
    "PresetTemplate",
    "PromptAuditSettings",
    "SafetyAuditSettings",
    "UsageSettings",
)


LOG = log_prefix("Config")
HIDDEN_PAGE_PRESERVE_PATHS: tuple[tuple[str, str], ...] = (
    ("user_limits", "enable_daily_limit"),
    ("user_limits", "daily_limit_count"),
    ("user_limits", "daily_limits_migrated"),
    ("prompt_templates", "presets"),
    ("prompt_templates", "presets_migrated"),
)


class ConfigManager(ConfigProviderParserMixin, ConfigTemplateStoreMixin):
    """Plugin configuration backed by the Dashboard Page settings store."""

    def __init__(
        self,
        config: AstrBotConfig,
        *,
        settings_file: Path | None = None,
        oauth_store: CodexOAuthStore | None = None,
    ):
        """Initialize the configuration manager.

        Args:
            config: Native AstrBot config used for legacy migration and standalone callers.
            settings_file: Optional path to the standalone `settings.json`
                storing all Page-managed sections. When omitted, all sections
                are read from and written to `config` directly.
            oauth_store: Credential storage for Codex OAuth suppliers.
        """
        self._config = config
        self._oauth_store = oauth_store
        self._page_store: PageSettingsStore | None = (
            PageSettingsStore(settings_file) if settings_file is not None else None
        )
        self._page_settings: dict[str, Any] = (
            self._page_store.load_or_migrate(
                {} if getattr(config, "first_deploy", False) else config
            )
            if self._page_store is not None
            else config
        )
        task_history_defaults = default_page_settings()["generation_task_history"]
        self._page_validator = ConfigValidator(
            {
                "api_providers": {
                    "type": "template_list",
                    "templates": load_provider_templates(),
                    "default": [],
                },
                "generation_task_history": {
                    "type": "object",
                    "default": task_history_defaults,
                    "items": {
                        key: {
                            "type": "bool" if isinstance(value, bool) else "int",
                            "default": value,
                        }
                        for key, value in task_history_defaults.items()
                    },
                },
            }
        )
        self._plugin_config: PluginConfig = PluginConfig()
        self._all_provider_configs: list[
            AdapterConfig
        ] = []  # Store all provider configs.
        self.load()

    def load(self) -> PluginConfig:
        """Load and parse plugin configuration."""
        self._migrate_daily_limits()
        self._validate_config_values()

        gen_cfg = self._get_config_section("generation")
        generation_runtime_cfg = self._get_config_section("generation_runtime")
        user_limits_cfg = self._get_config_section("user_limits")
        safety_cfg = self._get_config_section("safety_audit")
        prompt_templates_cfg = self._get_config_section("prompt_templates")
        if migrated := self.migrate_legacy_presets():
            logger.info(
                f"{LOG} 已将 {migrated} 个旧版预设迁移到预设模板，旧配置保持不变"
            )
        generation_task_history_cfg = self._get_config_section(
            "generation_task_history"
        )
        model_routing_cfg = self._get_config_section("model_routing")
        api_providers_raw = self._page_settings.get("api_providers", [])

        fallback_runtime_cfg = generation_runtime_cfg or gen_cfg
        all_provider_configs = self._load_provider_configs(
            api_providers_raw,
            fallback_runtime_cfg,
        )
        self.catalog = profiles(all_provider_configs)
        self.shortcuts = {
            cmd.casefold(): key
            for key, row in self.catalog.items()
            for cmd in row["shortcut_commands"]
        }
        from ..model_command import command_aliases

        self.command_aliases = command_aliases(model_routing_cfg, self.shortcuts)
        self.show_route = model_routing_cfg.get("show_route") is True
        self.same_model_sources = {
            s
            for s in ("explicit", "template")
            if s in (model_routing_cfg.get("same_model_sources") or [])
        }
        self.auto_route = model_routing_cfg.get("auto_route") is True
        self.prefer_session = model_routing_cfg.get("prefer_session", True) is True
        self._all_provider_configs = all_provider_configs
        model_routing_settings = self._parse_model_routing_settings(model_routing_cfg)

        self._plugin_config = PluginConfig(
            adapter_config=self._select_adapter_config(
                all_provider_configs,
                self._get_str(gen_cfg, "model", ""),
                model_order=model_routing_settings.model_order,
            ),
            usage_settings=self._parse_usage_settings(user_limits_cfg),
            generation_settings=self._parse_generation_settings(
                gen_cfg,
                generation_runtime_cfg,
                generation_task_history_cfg,
            ),
            model_routing_settings=model_routing_settings,
            safety_audit_settings=self._parse_safety_audit_settings(safety_cfg),
            presets=self._load_presets(
                prompt_templates_cfg.get("presets", []),
                prompt_templates_cfg.get("preset_templates", []),
                migrated=bool(prompt_templates_cfg.get(PRESETS_MIGRATED_FIELD)),
            ),
            personas=self._load_personas(prompt_templates_cfg.get("personas", [])),
            prompt_body_template_match=self._parse_prompt_body_template_match(
                prompt_templates_cfg
            ),
            enabled_llm_tools=set(self._page_settings["enable_llm_tool"]),
        )

        self._refresh_template_commands()
        return self._plugin_config

    def _refresh_template_commands(self):
        from ..model_command import template_commands

        self.template_commands = template_commands(
            self.presets,
            self.personas,
            set(self.shortcuts) | self.command_aliases,
            self._get_config_section("prompt_templates").get("shortcuts_enabled"),
        )

    def _save_page_settings(self) -> None:
        """Persist Page-managed sections to `settings.json` (or fallback config)."""
        if self._page_store is not None:
            self._page_store.data = self._page_settings
            self._page_store.save()
        else:
            self._config.save_config()

    def _migrate_daily_limits(self) -> None:
        """Copy the legacy session limit once, before schema normalization.

        AstrBot inserts schema defaults before constructing the plugin, so a
        missing-key fallback alone cannot recognize upgraded configurations.
        Keep the legacy fields unchanged for rollback.
        """
        cfg = self._get_config_section("user_limits")
        if self._get_bool(cfg, "daily_limits_migrated", False):
            return
        legacy_enabled = self._get_bool(cfg, "enable_daily_limit", False)
        if legacy_enabled:
            cfg["enable_group_daily_limit"] = True
        if (
            legacy_enabled
            or cfg.get("group_daily_limit_count", DEFAULT_DAILY_LIMIT_COUNT)
            == DEFAULT_DAILY_LIMIT_COUNT
        ):
            cfg["group_daily_limit_count"] = self._get_int(
                cfg, "daily_limit_count", DEFAULT_DAILY_LIMIT_COUNT, min_value=1
            )
        cfg["daily_limits_migrated"] = True
        self._page_settings["user_limits"] = cfg
        self._save_page_settings()

    def _parse_usage_settings(self, cfg: dict[str, Any]) -> UsageSettings:
        """Parse user limit settings from normalized config."""
        return UsageSettings(
            rate_limit_seconds=self._get_int(
                cfg,
                "rate_limit_seconds",
                DEFAULT_RATE_LIMIT_SECONDS,
                min_value=0,
            ),
            enable_daily_limit=self._get_bool(cfg, "enable_daily_limit", False),
            daily_limit_count=self._get_int(
                cfg,
                "daily_limit_count",
                DEFAULT_DAILY_LIMIT_COUNT,
                min_value=1,
            ),
            enable_group_daily_limit=self._get_bool(
                cfg, "enable_group_daily_limit", False
            ),
            group_daily_limit_count=self._get_int(
                cfg, "group_daily_limit_count", DEFAULT_DAILY_LIMIT_COUNT, min_value=1
            ),
            enable_user_daily_limit=self._get_bool(
                cfg, "enable_user_daily_limit", False
            ),
            user_daily_limit_count=self._get_int(
                cfg, "user_daily_limit_count", DEFAULT_DAILY_LIMIT_COUNT, min_value=1
            ),
            share_user_daily_limit_across_sessions=self._get_bool(
                cfg, "share_user_daily_limit_across_sessions", False
            ),
            max_image_size_mb=self._get_int(
                cfg,
                "max_image_size_mb",
                DEFAULT_MAX_IMAGE_SIZE_MB,
                min_value=1,
            ),
            umo_blacklist=self._parse_string_list(cfg.get("umo_blacklist", [])),
            admin_bypass_limits=self._get_bool(cfg, "admin_bypass_limits", True),
            umo_whitelist=self._parse_string_list(cfg.get("umo_whitelist", [])),
            blacklist_block_message=self._get_str(
                cfg,
                "blacklist_block_message",
                UsageSettings.blacklist_block_message,
            ),
        )

    def _parse_generation_settings(
        self,
        cfg: dict[str, Any],
        runtime_cfg: dict[str, Any],
        history_cfg: dict[str, Any],
    ) -> GenerationSettings:
        """Parse image generation behavior settings."""
        # Prefer the standalone runtime and task-history sections, but keep
        # reading old generation.* values when users upgrade from older versions.
        fallback_runtime_cfg = runtime_cfg or cfg
        fallback_history_cfg = history_cfg or cfg
        return GenerationSettings(
            default_aspect_ratio=self._get_str(
                cfg,
                "default_aspect_ratio",
                DEFAULT_ASPECT_RATIO,
            ),
            default_resolution=self._get_str(
                cfg,
                "default_resolution",
                DEFAULT_RESOLUTION,
            ),
            default_image_count=self._get_int(
                cfg,
                "default_image_count",
                DEFAULT_GENERATION_IMAGE_COUNT,
                min_value=1,
            ),
            max_image_count=self._get_int(
                cfg,
                "max_image_count",
                DEFAULT_MAX_GENERATION_IMAGE_COUNT,
                min_value=1,
            ),
            max_images_per_message=self._get_int(
                cfg,
                "max_images_per_message",
                DEFAULT_MAX_IMAGES_PER_MESSAGE,
                min_value=1,
            ),
            max_concurrent_tasks=self._get_int(
                fallback_runtime_cfg,
                "max_concurrent_tasks",
                DEFAULT_MAX_CONCURRENT_TASKS,
                min_value=1,
            ),
            max_running_generation_tasks=self._get_int(
                fallback_runtime_cfg,
                "max_running_generation_tasks",
                DEFAULT_MAX_RUNNING_GENERATION_TASKS,
                min_value=1,
            ),
            max_queued_generation_tasks=self._get_int(
                fallback_runtime_cfg,
                "max_queued_generation_tasks",
                DEFAULT_MAX_QUEUED_GENERATION_TASKS,
                min_value=1,
            ),
            enable_generation_task_history=self._get_bool(
                fallback_history_cfg,
                "enable_generation_task_history",
                DEFAULT_ENABLE_GENERATION_TASK_HISTORY,
            ),
            generation_task_history_limit=self._get_int(
                fallback_history_cfg,
                "generation_task_history_limit",
                DEFAULT_GENERATION_TASK_HISTORY_LIMIT,
                min_value=1,
            ),
            generation_task_history_retention_days=self._get_int(
                fallback_history_cfg,
                "generation_task_history_retention_days",
                DEFAULT_GENERATION_TASK_HISTORY_RETENTION_DAYS,
                min_value=0,
            ),
            persist_generated_images=self._get_bool(
                fallback_history_cfg,
                "persist_generated_images",
                DEFAULT_PERSIST_GENERATED_IMAGES,
            ),
            persisted_image_limit=self._get_int(
                fallback_history_cfg,
                "persisted_image_limit",
                DEFAULT_PERSISTED_IMAGE_LIMIT,
                min_value=0,
            ),
            resume_tasks_on_reload=self._get_bool(
                fallback_history_cfg,
                "resume_tasks_on_reload",
                DEFAULT_RESUME_TASKS_ON_RELOAD,
            ),
            resume_task_max_age_minutes=self._get_int(
                fallback_history_cfg,
                "resume_task_max_age_minutes",
                DEFAULT_RESUME_TASK_MAX_AGE_MINUTES,
                min_value=0,
            ),
            debug_request_logging=self._get_bool(
                fallback_runtime_cfg,
                "debug_request_logging",
                False,
            ),
            show_user_error_details=self._get_bool(
                fallback_runtime_cfg,
                "show_user_error_details",
                False,
            ),
            non_retryable_status_codes=self._parse_int_list(
                fallback_runtime_cfg.get(
                    "non_retryable_status_codes",
                    list(DEFAULT_NON_RETRYABLE_STATUS_CODES),
                ),
                list(DEFAULT_NON_RETRYABLE_STATUS_CODES),
            ),
            non_retryable_error_keywords=self._parse_string_list_config(
                fallback_runtime_cfg.get(
                    "non_retryable_error_keywords",
                    list(DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS),
                ),
                list(DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS),
            ),
            result_info_items=self._parse_result_info_items(cfg),
            start_task_message_template=self._get_str(
                cfg,
                "start_task_message_template",
                GenerationSettings.start_task_message_template,
            ),
        )

    def _parse_model_routing_settings(
        self, cfg: dict[str, Any]
    ) -> ModelRoutingSettings:
        """Parse model ordering, cross-channel retry, and fallback settings."""
        raw_fallbacks = cfg.get("model_fallbacks", [])
        model_fallbacks: dict[str, list[str]] = {}
        if isinstance(raw_fallbacks, dict):
            for source, targets in raw_fallbacks.items():
                src = str(source or "").strip()
                target_list = self._parse_string_list(targets)
                if src and target_list:
                    model_fallbacks[src] = target_list
        elif isinstance(raw_fallbacks, list):
            for item in raw_fallbacks:
                if not isinstance(item, str) or "=>" not in item:
                    continue
                src_raw, targets_raw = item.split("=>", 1)
                src = src_raw.strip()
                targets = [t.strip() for t in targets_raw.split(",") if t.strip()]
                if src and targets:
                    model_fallbacks[src] = targets

        return ModelRoutingSettings(
            enable_cross_channel_retry=self._get_bool(
                cfg,
                "enable_cross_channel_retry",
                DEFAULT_ENABLE_CROSS_CHANNEL_RETRY,
            ),
            enable_fallback_models=self._get_bool(
                cfg,
                "enable_fallback_models",
                DEFAULT_ENABLE_FALLBACK_MODELS,
            ),
            fallback_models=self._parse_string_list(cfg.get("fallback_models", [])),
            model_order=self._parse_string_list(cfg.get("model_order", [])),
            model_fallbacks=model_fallbacks,
        )

    def _parse_result_info_items(self, cfg: dict[str, Any]) -> set[str]:
        """Parse selected result information items."""
        selected = self._parse_string_list(
            cfg.get("result_info_items", list(DEFAULT_RESULT_INFO_ITEMS))
        )
        valid_items = set(ALL_RESULT_INFO_ITEMS)
        return {item for item in selected if item in valid_items}

    def _parse_prompt_body_template_match(self, cfg: dict[str, Any]) -> set[str]:
        """Parse selected prompt-body template match kinds.

        Args:
            cfg: Prompt template config section.

        Returns:
            Selected match kinds. Empty means prompt-body matching is off.
        """
        selected = self._parse_string_list(cfg.get("prompt_body_template_match", []))
        valid_items = set(ALL_PROMPT_BODY_TEMPLATE_MATCH_ITEMS)
        return {item for item in selected if item in valid_items}

    def _parse_safety_audit_settings(self, cfg: dict[str, Any]) -> SafetyAuditSettings:
        """Parse prompt and image audit settings."""
        prompt_audit_cfg = self._get_nested_section(cfg, "prompt_audit")
        image_audit_cfg = self._get_nested_section(cfg, "image_audit")

        return SafetyAuditSettings(
            umo_whitelist=self._parse_string_list(cfg.get("umo_whitelist", [])),
            prompt_audit=self._parse_prompt_audit_settings(prompt_audit_cfg),
            image_audit=self._parse_image_audit_settings(image_audit_cfg),
        )

    def _parse_prompt_audit_settings(self, cfg: dict[str, Any]) -> PromptAuditSettings:
        """Parse prompt audit settings."""
        return PromptAuditSettings(
            blocked_words=self._parse_string_list(cfg.get("blocked_words", [])),
            enable_ai_audit=self._get_bool(cfg, "enable_ai_audit", False),
            ai_provider_id=self._get_str(cfg, "ai_provider_id", ""),
            max_retry_attempts=self._get_int(
                cfg,
                "max_retry_attempts",
                DEFAULT_AUDIT_MAX_RETRY_ATTEMPTS,
                min_value=1,
            ),
            ai_prompt=self._get_str(cfg, "ai_prompt", PromptAuditSettings.ai_prompt),
        )

    def _parse_image_audit_settings(self, cfg: dict[str, Any]) -> ImageAuditSettings:
        """Parse image audit settings."""
        return ImageAuditSettings(
            enable_ai_audit=self._get_bool(cfg, "enable_ai_audit", False),
            ai_provider_id=self._get_str(cfg, "ai_provider_id", ""),
            max_retry_attempts=self._get_int(
                cfg,
                "max_retry_attempts",
                DEFAULT_AUDIT_MAX_RETRY_ATTEMPTS,
                min_value=1,
            ),
            ai_prompt=self._get_str(cfg, "ai_prompt", ImageAuditSettings.ai_prompt),
        )

    def reload(self) -> PluginConfig:
        """Reload plugin configuration from the Page settings store."""
        if self._page_store is not None:
            self._page_settings = self._page_store.load_or_migrate(self._config)
        return self.load()

    def _validate_config_values(self) -> None:
        """Validate Page settings and persist corrected values."""
        page_changed = self._validate_page_settings(self._page_settings)
        if self._oauth_store is not None:
            page_changed |= self._oauth_store.prepare_providers(
                self._page_settings.get("api_providers"), legacy_config=True
            )
        if page_changed:
            self._save_page_settings()

    def _validate_page_settings(self, settings: dict[str, Any]) -> bool:
        changed = self._page_validator.validate(settings)
        enabled_tools = self._parse_enabled_llm_tools(
            settings.get("enable_llm_tool", list(DEFAULT_ENABLED_LLM_TOOLS))
        )
        if enabled_tools != settings.get("enable_llm_tool"):
            settings["enable_llm_tool"] = enabled_tools
            changed = True
        return changed

    def _get_config_section(self, name: str) -> dict[str, Any]:
        """Return a dictionary config section from the owning config store."""
        value = self._page_settings.get(name, {})
        if isinstance(value, dict):
            return value
        logger.warning(f"{LOG} 配置项 {safe_log_text(name)} 格式错误，已按空对象处理")
        return {}

    def _get_nested_section(self, cfg: dict[str, Any], key: str) -> dict[str, Any]:
        """Return a nested dictionary section, falling back to an empty dict."""
        value = cfg.get(key, {})
        if isinstance(value, dict):
            return value
        logger.warning(f"{LOG} 配置项 {key} 格式错误，已按空对象处理")
        return {}

    def _get_str(
        self,
        cfg: dict[str, Any],
        key: str,
        default: str,
        *,
        strip: bool = True,
    ) -> str:
        """Read a config value as string."""
        value = cfg.get(key, default)
        if value is None:
            value = default
        parsed = str(value)
        return parsed.strip() if strip else parsed

    def _get_bool(self, cfg: dict[str, Any], key: str, default: bool) -> bool:
        """Read a config value as bool without treating arbitrary strings as true."""
        value = cfg.get(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes", "on"}:
                return True
            if normalized in {"false", "0", "no", "off", ""}:
                return False
        return default

    def _get_int(
        self,
        cfg: dict[str, Any],
        key: str,
        default: int,
        *,
        min_value: int,
    ) -> int:
        """Read a config value as int and clamp it."""
        return self._coerce_int(cfg.get(key, default), default, min_value=min_value)

    def _parse_enabled_llm_tools(self, raw: Any) -> list[str]:
        """Parse enabled LLM tool names from list config."""
        if isinstance(raw, bool):
            return list(ALL_LLM_TOOLS) if raw else []

        if not isinstance(raw, list):
            logger.warning(f"{LOG} enable_llm_tool 配置格式错误，已按空列表处理")
            return []

        selected: list[str] = []
        for item in raw:
            tool_name = str(item).strip()
            if tool_name in ALL_LLM_TOOLS and tool_name not in selected:
                selected.append(tool_name)
        return selected

    def _coerce_int(self, value: Any, default: int, *, min_value: int) -> int:
        """Safely coerce a value to int and clamp it."""
        if isinstance(value, bool):
            return default
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        return max(min_value, parsed)

    def _parse_int_list(self, raw: Any, default: list[int]) -> list[int]:
        """Parse a list-like config value into unique integers."""
        if not isinstance(raw, list):
            return list(default)

        result: list[int] = []
        for item in raw:
            if isinstance(item, bool):
                continue
            try:
                value = int(item)
            except (TypeError, ValueError):
                continue
            if value not in result:
                result.append(value)
        return result

    def _parse_string_list(self, raw: Any) -> list[str]:
        """Parse a list-like config value into non-empty strings."""
        if not isinstance(raw, list):
            return []
        return [item for item in (str(v).strip() for v in raw) if item]

    def _parse_string_list_config(self, raw: Any, default: list[str]) -> list[str]:
        """Parse a string list config value while preserving explicit empty lists."""
        if not isinstance(raw, list):
            return list(default)
        return self._parse_string_list(raw)

    def save_model_setting(self, model: str) -> None:
        """Save the active global default model setting."""
        self._page_settings.setdefault("generation", {})["model"] = model
        self._save_page_settings()

    def export_full_config(self) -> dict[str, Any]:
        """Return the Page settings as a JSON-safe snapshot."""
        defaults = default_page_settings()
        return {
            key: copy.deepcopy(self._page_settings.get(key, defaults[key]))
            for key in PAGE_CONFIG_KEYS
        }

    def draft_catalog(self, providers):
        return profiles(self._load_provider_configs(providers, {}))

    def save_full_config(self, incoming: dict[str, Any], *, sessions=None) -> None:
        """Save configuration edits from the Dashboard Page."""
        next_page = self.export_full_config()
        for key in PAGE_CONFIG_KEYS:
            if key in incoming:
                next_page[key] = copy.deepcopy(incoming[key])

        for section_key, field_key in HIDDEN_PAGE_PRESERVE_PATHS:
            existing_section = self._page_settings.get(section_key)
            target_section = next_page[section_key]
            if (
                isinstance(existing_section, dict)
                and isinstance(target_section, dict)
                and field_key in existing_section
                and field_key not in target_section
            ):
                target_section[field_key] = copy.deepcopy(existing_section[field_key])

        from .http_settings import validate_http

        for item in next_page.get("api_providers", []):
            if isinstance(item, dict):
                validate_http(item)
        self._validate_page_settings(next_page)
        catalog = self.draft_catalog(next_page["api_providers"])
        if sessions is not None:
            from ..routing.preview import check_removed

            check_removed(
                self.catalog.keys() - catalog.keys(),
                next_page,
                self._parse_model_routing_settings(next_page["model_routing"]),
                sessions,
            )
        from ..model_command import (
            command_aliases,
            occupied_commands,
            template_commands,
        )

        sources = next_page["model_routing"].get("same_model_sources", [])
        if not isinstance(sources, list) or any(
            v not in ("explicit", "template") for v in sources
        ):
            raise ValueError("同名模型切换范围无效")
        taken = occupied_commands()
        shortcuts = {
            name.casefold() for p in catalog.values() for name in p["shortcut_commands"]
        }
        aliases = command_aliases(next_page.get("model_routing", {}), shortcuts)
        templates = next_page.get("prompt_templates", {})
        enabled = templates.get("shortcuts_enabled")
        if enabled is not None and not isinstance(enabled, bool):
            raise ValueError("模板快捷指令开关应为布尔值")
        for key, field in (
            ("preset_templates", "preset_name"),
            ("personas", "persona_name"),
        ):
            seen = {}
            for item in templates.get(key, []):
                if not isinstance(item, dict):
                    continue
                name = str(item.get(field) or item.get("name") or "").strip()
                active = item.get("shortcut_enabled") if enabled is None else enabled
                if name in seen and (seen[name] or active):
                    raise ValueError(f"启用快捷指令的模板名称重复：{name}")
                seen[name] = active
        commands = template_commands(
            self._load_presets(
                [], templates.get("preset_templates", []), migrated=True
            ),
            self._load_personas(templates.get("personas", [])),
            shortcuts | aliases,
            enabled,
        )
        conflicts = (aliases | set(commands)) & taken
        if conflicts:
            raise ValueError("生图指令与已有命令冲突：" + ", ".join(sorted(conflicts)))
        for row in catalog.values():
            for command in row["shortcut_commands"]:
                if command.casefold() in taken:
                    raise ValueError(f"快捷指令与已注册命令冲突: {command}")
        if self._oauth_store is not None:
            self._oauth_store.prepare_providers(next_page.get("api_providers"))

        if self._page_store is not None:
            previous = self._page_store.data
            self._page_store.data = next_page
            try:
                self._page_store.save()
            except Exception:
                self._page_store.data = previous
                raise
            self._page_settings = next_page
        else:
            self._config.update(next_page)
            self._save_page_settings()

    def template_model(self, presets, personas):
        """First bound preset wins; otherwise try the first bound persona."""
        for names, items in ((presets, self.presets), (personas, self.personas)):
            for name in names or []:
                if name in items and items[name].model:
                    return items[name].model
        return ""

    def resolve_adapter_config(
        self,
        model_setting: str | None = None,
        *,
        fallback_to_default: bool = True,
        require_listed_model: bool = True,
    ) -> AdapterConfig | None:
        """Resolve an adapter config for a specific model or the global default.

        Args:
            model_setting: Optional `provider/model` string.
            fallback_to_default: Whether to return the global default when the
                explicit model cannot be resolved.
            require_listed_model: Whether the model must exist in the provider's
                `available_models` list.

        Returns:
            Matching adapter configuration, global default, or ``None``.
        """
        normalized = str(model_setting or "").strip()
        if normalized:
            matched = self._match_adapter_config(
                self._all_provider_configs,
                normalized,
                require_listed_model=require_listed_model,
                model_order=self._plugin_config.model_routing_settings.model_order,
            )
            if matched is not None:
                return matched
        return self._plugin_config.adapter_config if fallback_to_default else None

    def resolve_failover_candidates(
        self,
        primary_model_key: str,
    ) -> list[tuple[str, str, AdapterConfig]]:
        """Build ordered failover candidates for a primary `provider/model` key.

        Order:
        1. Same-model cross-channel candidates (when enabled), ordered by
           `available_models` priority.
        2. Per-model fallback overrides if configured for `primary_model_key`,
           otherwise the global `fallback_models` chain (when enabled).

        Args:
            primary_model_key: Canonical `provider/model` key that failed first.

        Returns:
            List of `(model_key, reason, adapter_config)` tuples where `reason`
            is `"cross_channel"` or `"fallback"`.
        """
        primary = str(primary_model_key or "").strip()
        routing = self._plugin_config.model_routing_settings
        if (
            not routing.enable_cross_channel_retry
            and not routing.enable_fallback_models
        ):
            return []

        seen: set[str] = {primary} if primary else set()
        candidates: list[tuple[str, str, AdapterConfig]] = []

        if routing.enable_cross_channel_retry and "/" in primary:
            _, primary_model_name = primary.split("/", 1)
            primary_model_name = primary_model_name.strip()
            if primary_model_name:
                for candidate_key in self.available_models:
                    if candidate_key in seen or "/" not in candidate_key:
                        continue
                    _, cand_model_name = candidate_key.split("/", 1)
                    if cand_model_name.strip() != primary_model_name:
                        continue
                    cfg = self.resolve_adapter_config(
                        candidate_key,
                        fallback_to_default=False,
                        require_listed_model=True,
                    )
                    if cfg is not None:
                        seen.add(candidate_key)
                        candidates.append((candidate_key, "cross_channel", cfg))

        if routing.enable_fallback_models:
            fallback_keys = (
                routing.model_fallbacks.get(primary) or routing.fallback_models
            )
            for fb_key in fallback_keys:
                normalized = str(fb_key or "").strip()
                if not normalized or normalized in seen:
                    continue
                cfg = self.resolve_adapter_config(
                    normalized,
                    fallback_to_default=False,
                    require_listed_model=True,
                )
                if cfg is not None:
                    seen.add(normalized)
                    candidates.append((normalized, "fallback", cfg))

        return candidates

    @property
    def model_routing_settings(self) -> ModelRoutingSettings:
        """Return model ordering, cross-channel retry, and fallback settings."""
        return self._plugin_config.model_routing_settings

    @property
    def available_models(self) -> list[str]:
        """Return all configured selectable models in `provider/model` format."""
        return self._build_model_choices(
            self._all_provider_configs,
            model_order=self._plugin_config.model_routing_settings.model_order,
        )

    @property
    def all_provider_configs(self) -> list[AdapterConfig]:
        """Return parsed configurations for every configured provider."""
        return list(self._all_provider_configs)

    # Convenience property accessors.
    @property
    def adapter_config(self) -> AdapterConfig | None:
        """Return the active adapter configuration."""
        return self._plugin_config.adapter_config

    @property
    def presets(self) -> dict[str, PresetTemplate]:
        """Return configured prompt presets."""
        return self._plugin_config.presets

    @property
    def personas(self) -> dict[str, PersonaTemplate]:
        """Return configured persona templates."""
        return self._plugin_config.personas

    @property
    def prompt_body_template_match(self) -> set[str]:
        """Return selected prompt-body template match kinds."""
        return self._plugin_config.prompt_body_template_match

    @property
    def match_templates_in_prompt_body(self) -> bool:
        """Return whether any prompt-body template matching is enabled."""
        return bool(self._plugin_config.prompt_body_template_match)

    def prompt_body_presets(self) -> dict[str, PresetTemplate]:
        """Return presets scanned in prompt body, or empty when disabled."""
        selected = self._plugin_config.prompt_body_template_match
        if PROMPT_BODY_MATCH_PRESET not in selected:
            return {}
        return self._plugin_config.presets

    def prompt_body_personas(self) -> dict[str, PersonaTemplate]:
        """Return personas scanned in prompt body, or empty when disabled."""
        selected = self._plugin_config.prompt_body_template_match
        if PROMPT_BODY_MATCH_PERSONA not in selected:
            return {}
        return self._plugin_config.personas

    @property
    def agent_delivery(self) -> bool:
        return self._page_settings["generation"].get("agent_delivery", True) is True

    def is_llm_tool_enabled(self, tool_name: str) -> bool:
        """Return whether an LLM tool is enabled."""
        return tool_name in self._plugin_config.enabled_llm_tools

    @property
    def default_aspect_ratio(self) -> str:
        """Return the default aspect ratio."""
        return self._plugin_config.generation_settings.default_aspect_ratio

    @property
    def default_resolution(self) -> str:
        """Return the default resolution."""
        return self._plugin_config.generation_settings.default_resolution

    @property
    def default_image_count(self) -> int:
        """Return the default image count per request."""
        return min(
            self._plugin_config.generation_settings.default_image_count,
            self.max_image_count,
        )

    @property
    def max_image_count(self) -> int:
        """Return the maximum image count per request."""
        return self._plugin_config.generation_settings.max_image_count

    @property
    def max_images_per_message(self) -> int:
        """Return the maximum number of images sent per message."""
        return self._plugin_config.generation_settings.max_images_per_message

    @property
    def max_concurrent_tasks(self) -> int:
        """Return the maximum concurrent adapter requests."""
        return self._plugin_config.generation_settings.max_concurrent_tasks

    @property
    def max_running_generation_tasks(self) -> int:
        """Return the maximum number of concurrently running generation tasks."""
        return self._plugin_config.generation_settings.max_running_generation_tasks

    @property
    def max_queued_generation_tasks(self) -> int:
        """Return the maximum number of queued generation tasks."""
        return self._plugin_config.generation_settings.max_queued_generation_tasks

    @property
    def enable_generation_task_history(self) -> bool:
        """Return whether generation task history persistence is enabled."""
        return self._plugin_config.generation_settings.enable_generation_task_history

    @property
    def generation_task_history_limit(self) -> int:
        """Return the generation task history item limit."""
        return self._plugin_config.generation_settings.generation_task_history_limit

    @property
    def generation_task_history_retention_days(self) -> int:
        """Return generation task history retention days."""
        return self._plugin_config.generation_settings.generation_task_history_retention_days

    @property
    def persist_generated_images(self) -> bool:
        """Return whether generated images are persisted in the plugin data dir."""
        return self._plugin_config.generation_settings.persist_generated_images

    @property
    def persisted_image_limit(self) -> int:
        """Return the persisted image count limit; 0 means unlimited."""
        return self._plugin_config.generation_settings.persisted_image_limit

    @property
    def resume_tasks_on_reload(self) -> bool:
        """Return whether unfinished tasks should resume after plugin reload."""
        return self._plugin_config.generation_settings.resume_tasks_on_reload

    @property
    def resume_task_max_age_minutes(self) -> int:
        """Return max age in minutes for resuming tasks; 0 disables expiry."""
        return self._plugin_config.generation_settings.resume_task_max_age_minutes

    @property
    def result_info_items(self) -> set[str]:
        """Return result metadata items shown after successful generation."""
        return self._plugin_config.generation_settings.result_info_items

    def should_show_result_info(self, item: str) -> bool:
        """Return whether one result metadata item is enabled."""
        return item in self.result_info_items

    @property
    def start_task_message_template(self) -> str:
        """Return the start-task message template."""
        return self._plugin_config.generation_settings.start_task_message_template

    @property
    def show_user_error_details(self) -> bool:
        """Return whether detailed user-facing errors are enabled."""
        return self._plugin_config.generation_settings.show_user_error_details

    @property
    def usage_settings(self) -> UsageSettings:
        """Return usage limit settings."""
        return self._plugin_config.usage_settings

    @property
    def safety_audit_settings(self) -> SafetyAuditSettings:
        """Return safety audit settings."""
        return self._plugin_config.safety_audit_settings
