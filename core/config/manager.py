"""Plugin configuration management module."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.core.config.astrbot_config import AstrBotConfig

from ..oauth import CodexOAuthStore
from ..routing.auto.validation import PREFIX, validate_routes
from ..routing.catalog import AUTO, ModelConfigError, profiles, route_keys
from ..routing.logical import model_defaults
from ..shared.constants import (
    ALL_LLM_TOOLS,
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
    DEFAULT_MAX_RETRY_ATTEMPTS,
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
from .templates import ConfigTemplateStoreMixin
from .validator import ConfigValidator, normalize_settings, validate_settings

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
            config: In-memory settings for standalone callers.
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
            self._page_store.load() if self._page_store is not None else config
        )
        task_history_defaults = default_page_settings()["history"]
        self._page_validator = ConfigValidator(
            {
                "api_providers": {
                    "type": "template_list",
                    "templates": load_provider_templates(),
                    "default": [],
                },
                "history": {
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
        self._validate_config_values()
        return self._parse_settings()

    def _parse_settings(self, *, check_host=False):
        gen_cfg = self._get_config_section("generation")
        generation_runtime_cfg = self._get_config_section("generation_runtime")
        user_limits_cfg = self._get_config_section("user_limits")
        safety_cfg = self._get_config_section("safety_audit")
        prompt_templates_cfg = self._get_config_section("prompt_templates")
        generation_task_history_cfg = self._get_config_section("history")
        model_routing_cfg = self._get_config_section("routing")
        api_providers_raw = self._page_settings.get("api_providers", [])

        retry = self._get_config_section("retry")
        runtime = {
            **generation_runtime_cfg,
            **retry,
            "max_retry_attempts": retry.get("max_attempts", DEFAULT_MAX_RETRY_ATTEMPTS),
        }
        inputs = (
            api_providers_raw,
            runtime,
            self._page_settings.get("models", {}),
        )
        if getattr(self, "_provider_inputs", None) != inputs:
            providers = self._configured_providers(*inputs)
            catalog = profiles(providers)
            self._provider_inputs = copy.deepcopy(inputs)
            self._all_provider_configs = providers
            self.catalog = catalog
        all_provider_configs = self._all_provider_configs
        self.routes = validate_routes(model_routing_cfg, self.catalog)
        self.default_choice = self._get_str(model_routing_cfg, "default_model", "")
        model_routing_settings = self.parse_model_routing_settings(
            self._get_config_section("failover")
        )

        defaults = route_keys(
            self.catalog,
            self.default_choice,
        )
        if not defaults and (
            not self.default_choice
            or self.default_choice.startswith(PREFIX)
            or self.default_choice.casefold() in AUTO
        ):
            defaults = [
                k
                for k in self._build_model_choices(all_provider_configs)
                if self.catalog[k]["enabled"]
            ]
        self._plugin_config = PluginConfig(
            adapter_config=self._match_adapter_config(
                all_provider_configs,
                defaults[0],
            )
            if defaults
            else None,
            usage_settings=self._parse_usage_settings(user_limits_cfg),
            generation_settings=self._parse_generation_settings(
                gen_cfg,
                runtime,
                generation_task_history_cfg,
            ),
            model_routing_settings=model_routing_settings,
            safety_audit_settings=self._parse_safety_audit_settings(safety_cfg),
            presets=self._load_presets(
                prompt_templates_cfg.get("preset_templates", []),
            ),
            personas=self._load_personas(prompt_templates_cfg.get("personas", [])),
            enabled_llm_tools=set(self._page_settings["enable_llm_tool"]),
        )

        self.generation.default_image_count = min(
            self.generation.default_image_count, self.generation.max_image_count
        )
        self.command_index, self.shortcuts, self.shortcut_warnings = (
            self._compile_commands(
                self._page_settings,
                self.catalog,
                self.presets,
                self.personas,
                check_host=check_host,
            )
        )
        return self._plugin_config

    @staticmethod
    def _compile_commands(
        settings, catalog, presets, personas, *, check_host=False, rows=None
    ):
        from ..commands.parser import name_index
        from ..model_command import add_auto_shortcuts, compile_shortcuts

        index = name_index(
            catalog,
            presets,
            personas,
            settings.get("routing", {}).get("routes", {}),
        )
        commands = compile_shortcuts(
            settings.get("shortcuts", []), index, check_host=check_host
        )

        warnings = add_auto_shortcuts(
            commands, settings, catalog, presets, personas, rows=rows
        )
        return index, commands, warnings

    def refresh_shortcut_overview(self):
        """Refresh runtime bindings after host plugins were enabled or disabled."""
        rows = []
        self.command_index, self.shortcuts, self.shortcut_warnings = (
            self._compile_commands(
                self._page_settings,
                self.catalog,
                self.presets,
                self.personas,
                rows=rows,
            )
        )
        return rows

    def _save_page_settings(self) -> None:
        """Persist Page-managed sections to `settings.json` (or fallback config)."""
        if self._page_store is not None:
            self._page_store.data = self._page_settings
            self._page_store.save()
        else:
            self._config.save_config()

    def normalize_image_count(self, value: Any) -> int:
        """Normalize requested image count using configured bounds."""
        try:
            count = int(value)
        except (TypeError, ValueError):
            count = self.generation.default_image_count
        return max(1, min(count, self.generation.max_image_count))

    def _parse_usage_settings(self, cfg: dict[str, Any]) -> UsageSettings:
        """Parse user limit settings from normalized config."""
        return UsageSettings(
            rate_limit_seconds=self._get_int(
                cfg,
                "rate_limit_seconds",
                DEFAULT_RATE_LIMIT_SECONDS,
                min_value=0,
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
                "enabled",
                DEFAULT_ENABLE_GENERATION_TASK_HISTORY,
            ),
            generation_task_history_limit=self._get_int(
                fallback_history_cfg,
                "limit",
                DEFAULT_GENERATION_TASK_HISTORY_LIMIT,
                min_value=1,
            ),
            generation_task_history_retention_days=self._get_int(
                fallback_history_cfg,
                "retention_days",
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

    def parse_model_routing_settings(self, cfg: dict[str, Any]) -> ModelRoutingSettings:
        """Parse cross-channel and cross-model failover settings."""
        channel = cfg.get("cross_channel", {})
        model = cfg.get("cross_model", {})
        if not isinstance(channel, dict) or not isinstance(model, dict):
            raise ModelConfigError("回退策略格式无效")
        model_fallbacks = model.get("overrides", {})
        if not isinstance(model_fallbacks, dict) or not all(
            isinstance(k, str)
            and k.strip()
            and isinstance(v, list)
            and all(isinstance(target, str) and target.strip() for target in v)
            for k, v in model_fallbacks.items()
        ):
            raise ValueError("模型专属回退应为模型到候选模型列表的映射")
        if len({k.casefold() for k in model_fallbacks}) != len(model_fallbacks):
            raise ValueError("模型专属回退存在重复的模型键")

        from ..adapters.retry import SWITCH_KINDS

        default_failures = list(SWITCH_KINDS)
        failures = channel.get("failures", default_failures)
        model_failures = model.get("failures", default_failures)
        for values in (failures, model_failures):
            if not isinstance(values, list) or any(
                v not in SWITCH_KINDS for v in values
            ):
                raise ValueError("未知回退错误类型")
        return ModelRoutingSettings(
            failures=failures,
            model_failures=model_failures,
            max_attempts=self._get_int(cfg, "max_attempts", 0, min_value=0),
            enable_cross_channel_retry=self._get_bool(
                channel,
                "enabled",
                DEFAULT_ENABLE_CROSS_CHANNEL_RETRY,
            ),
            enable_fallback_models=self._get_bool(
                model,
                "enabled",
                DEFAULT_ENABLE_FALLBACK_MODELS,
            ),
            fallback_models=self._parse_string_list(model.get("defaults", [])),
            model_fallbacks=model_fallbacks,
        )

    def _parse_result_info_items(self, cfg: dict[str, Any]) -> set[str]:
        """Parse selected result information items."""
        selected = self._parse_string_list(
            cfg.get("result_info_items", list(DEFAULT_RESULT_INFO_ITEMS))
        )
        valid_items = set(ALL_RESULT_INFO_ITEMS)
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
            self._page_settings = self._page_store.load()
        return self.load()

    def _validate_config_values(self) -> None:
        """Validate Page settings and persist corrected values."""
        if self._page_store is None and self._page_settings:
            validate_settings(self._page_settings)
        page_changed = self._validate_page_settings(self._page_settings)
        if self._oauth_store is not None:
            page_changed |= self._oauth_store.prepare_providers(
                self._page_settings.get("api_providers")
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

    def export_full_config(self) -> dict[str, Any]:
        """Return the Page settings as a JSON-safe snapshot."""
        defaults = default_page_settings()
        return {
            key: copy.deepcopy(self._page_settings.get(key, defaults[key]))
            for key in PAGE_CONFIG_KEYS
        }

    def _configured_providers(self, raw, runtime, models):
        providers = self._load_provider_configs(raw, runtime)
        defaults = model_defaults(models)
        for provider in providers:
            provider.extra["_logical_defaults"] = defaults
        return providers

    def dashboard_catalog(self, providers, models):
        from ..routing.catalog import dashboard_catalog

        return dashboard_catalog(self._configured_providers(providers, {}, models))

    def draft_catalog(self, providers, models=None):
        if models is None:
            models = self._page_settings.get("models", {})
        return profiles(self._configured_providers(providers, {}, models))

    def prepare_config(self, incoming, sessions, previous_sessions):
        """Parse an isolated candidate without publishing it or touching the stores."""
        from .bindings import invalid_bindings
        from .http_settings import validate_http

        current = self.export_full_config()
        page = normalize_settings({**current, **incoming})
        self._validate_page_settings(page)
        for item in page["api_providers"]:
            validate_http(item)
        candidate = copy.copy(self)
        candidate._page_settings = page
        candidate._parse_settings(check_host=True)
        invalid = invalid_bindings(page, sessions, candidate.catalog, candidate.routes)
        if invalid:
            invalid -= invalid_bindings(
                current, previous_sessions, self.catalog, self.routes
            )
        if invalid:
            raise ValueError(
                "模型引用不可用，请先解除绑定："
                + "、".join(f"{key}（{label}）" for label, key in sorted(invalid))
            )
        return candidate

    def publish_config(self, candidate):
        """Persist first, then publish the parsed state to existing manager users."""
        page = candidate._page_settings
        if self._oauth_store and self._oauth_store.prepare_providers(
            page["api_providers"]
        ):
            candidate._parse_settings(check_host=True)
        if self._page_store is not None:
            self._page_store.save(page)
        else:
            previous = dict(self._config)
            self._config.update(page)
            try:
                self._config.save_config()
            except Exception:
                self._config.clear()
                self._config.update(previous)
                raise
            candidate._page_settings = self._config
        for name in (
            "_page_settings",
            "_provider_inputs",
            "_all_provider_configs",
            "catalog",
            "routes",
            "default_choice",
            "_plugin_config",
            "command_index",
            "shortcuts",
            "shortcut_warnings",
        ):
            setattr(self, name, getattr(candidate, name))

    def save_full_config(self, incoming: dict[str, Any], *, sessions=None) -> None:
        candidate = self.prepare_config(incoming, sessions or {}, sessions or {})
        self.publish_config(candidate)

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
            target = normalized
            if require_listed_model or "/" not in normalized:
                candidates = route_keys(
                    self.catalog,
                    normalized,
                )
                target = candidates[0] if candidates else ""
            if target:
                matched = self._match_adapter_config(
                    self._all_provider_configs,
                    target,
                    require_listed_model=require_listed_model,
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
           channel priority, then provider and model declaration order.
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
        from ..routing.catalog import fallback_plan

        candidates = []
        for key, reason in fallback_plan(self.catalog, primary, routing):
            cfg = self.resolve_adapter_config(
                key, fallback_to_default=False, require_listed_model=True
            )
            if cfg is not None:
                candidates.append((key, reason, cfg))
        return candidates

    @property
    def model_routing_settings(self) -> ModelRoutingSettings:
        """Return cross-channel and cross-model failover settings."""
        return self._plugin_config.model_routing_settings

    @property
    def route_options(self):
        return {
            PREFIX + k: {
                "display_name": v.get("display_name") or k,
                "type": "route",
                "aliases": [],
                "enabled": True,
            }
            for k, v in self.routes.items()
        }

    @staticmethod
    def _natural_sort_key(text: str):
        norm = re.sub(r"[\s_-]+", " ", text).strip()
        return [
            (0, int(part)) if part.isdigit() else (1, part.casefold())
            for part in re.split(r"(\d+)", norm)
            if part
        ]

    @property
    def logical_models(self) -> list[str]:
        """Return distinct logical model IDs that have at least one enabled channel."""
        groups: dict[str, tuple[str, str]] = {}
        for key in self.available_models:
            p = self.catalog[key]
            logical_id = p["logical_id"]
            folded = logical_id.casefold()
            if folded not in groups:
                groups[folded] = (
                    logical_id,
                    p.get("display_name") or logical_id,
                )
        return [
            logical_id
            for logical_id, _ in sorted(
                groups.values(),
                key=lambda item: (
                    self._natural_sort_key(item[1]),
                    item[0].casefold(),
                ),
            )
        ]

    @property
    def choices(self):
        routes = sorted(
            self.route_options,
            key=lambda k: (
                0 if k == self.default_choice else 1,
                (self.route_options[k].get("display_name") or k).casefold(),
                k.casefold(),
            ),
        )
        return [*routes, *self.logical_models, *self.available_models]

    @property
    def available_models(self) -> list[str]:
        """Return all configured selectable models sorted by provider then model name."""
        ordered = self._build_model_choices(
            self._all_provider_configs,
        )
        enabled = [key for key in ordered if self.catalog[key]["enabled"]]
        provider_pos = {cfg.name: i for i, cfg in enumerate(self._all_provider_configs)}

        def sort_key(key: str):
            p = self.catalog[key]
            provider = key.split("/", 1)[0] if "/" in key else ""
            model_label = p.get("display_name") or p.get("logical_id") or key
            return (
                provider_pos.get(provider, len(provider_pos)),
                provider.casefold(),
                self._natural_sort_key(model_label),
                key.casefold(),
            )

        return sorted(enabled, key=sort_key)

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
    def agent_delivery(self) -> bool:
        return self._page_settings["generation"].get("agent_delivery", True) is True

    def is_llm_tool_enabled(self, tool_name: str) -> bool:
        """Return whether an LLM tool is enabled."""
        return tool_name in self._plugin_config.enabled_llm_tools

    @property
    def generation(self) -> GenerationSettings:
        return self._plugin_config.generation_settings

    def should_show_result_info(self, item: str) -> bool:
        return item in self.generation.result_info_items

    @property
    def usage_settings(self) -> UsageSettings:
        """Return usage limit settings."""
        return self._plugin_config.usage_settings

    @property
    def safety_audit_settings(self) -> SafetyAuditSettings:
        """Return safety audit settings."""
        return self._plugin_config.safety_audit_settings
