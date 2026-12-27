"""Provider configuration parsing helpers."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from astrbot.api import logger

from ..oauth.codex_oauth import PROVIDER_ID_FIELD
from ..shared.constants import (
    DEFAULT_MAX_RETRY_ATTEMPTS,
    DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS,
    DEFAULT_NON_RETRYABLE_STATUS_CODES,
    DEFAULT_TIMEOUT,
)
from ..shared.logging import log_prefix, safe_log_text
from ..shared.types import AdapterConfig, AdapterType

PROVIDER_COMMON_FIELDS = frozenset(
    {
        "__template_key",
        "name",
        "base_url",
        "proxy",
        "api_keys",
        "available_models",
        "capability_options",
        "timeout",
        "max_retry_attempts",
    }
)

ADAPTER_EXTRA_DEFAULTS: dict[AdapterType, dict[str, Any]] = {
    AdapterType.OPENAI_CHAT: {
        "prompt_prefix": "Generate an image: ",
        "modalities": ["image", "text"],
    },
    AdapterType.OPENAI: {
        "enable_streaming": True,
        "output_format": "png",
        "auto_gif": False,
        "send_gif_storyboard": True,
        "frame_count": 9,
        "frame_duration_ms": 200,
        "gif_size": "auto",
    },
    AdapterType.AGNES_AI: {"response_format": "base64"},
    AdapterType.CODEX_RESPONSES: {"endpoint": "/codex/responses"},
    AdapterType.CODEX_OAUTH: {
        "controller_model": "",
        "output_format": "",
    },
}
LOG = log_prefix("Config")


class ConfigProviderParserMixin:
    """Mixin for parsing image provider configuration."""

    def _load_provider_configs(
        self, raw_providers: Any, gen_cfg: dict[str, Any]
    ) -> list[AdapterConfig]:
        """Parse all provider templates into normalized adapter configs."""
        if not isinstance(raw_providers, list):
            logger.warning(f"{LOG} api_providers 配置格式错误，已按空列表处理")
            return []

        provider_configs: list[AdapterConfig] = []
        for provider_item in raw_providers:
            if not isinstance(provider_item, dict):
                continue
            if parsed := self._parse_provider_config(provider_item, gen_cfg):
                provider_configs.append(parsed)
        from ..adapters.scheduling import merge_limits

        merge_limits(provider_configs)
        return provider_configs

    def _parse_provider_config(
        self,
        provider_item: dict[str, Any],
        gen_cfg: dict[str, Any],
    ) -> AdapterConfig | None:
        """Parse one provider item with global fallback and provider overrides."""
        adapter_type = self._parse_adapter_type(provider_item)
        if not adapter_type:
            return None

        base_url = (
            ""
            if adapter_type == AdapterType.CODEX_OAUTH
            else str(provider_item.get("base_url") or "").strip()
        )
        proxy = str(provider_item.get("proxy") or "").strip() or None

        from ..adapters.scheduling import validate_schedule

        validate_schedule(provider_item)
        policy = provider_item.get("retry_policy", "legacy")
        attempts = self._get_provider_int_override(
            provider_item if policy == "legacy" else {},
            gen_cfg,
            "max_retry_attempts",
            DEFAULT_MAX_RETRY_ATTEMPTS,
            min_value=0,
        )
        if policy == "disabled":
            attempts = 1
        elif policy == "custom":
            attempts = 1 + provider_item.get("retry_count", 0)
        return AdapterConfig(
            type=adapter_type,
            name=str(provider_item.get("name", "")).strip(),
            base_url=self._clean_base_url(
                base_url,
                preserve_version_path=adapter_type
                in {
                    AdapterType.CUSTOM_HTTP,
                    AdapterType.CODEX_RESPONSES,
                    AdapterType.COMFYUI,
                },
            ),
            api_keys=self._parse_string_list(provider_item.get("api_keys", [])),
            available_models=self._parse_string_list(
                provider_item.get("available_models", [])
            ),
            proxy=proxy,
            timeout=self._get_provider_int_override(
                provider_item,
                gen_cfg,
                "timeout",
                DEFAULT_TIMEOUT,
                min_value=1,
            ),
            max_retry_attempts=attempts,
            debug_request_logging=self._get_bool(
                gen_cfg, "debug_request_logging", False
            ),
            show_user_error_details=self._get_bool(
                gen_cfg, "show_user_error_details", False
            ),
            non_retryable_status_codes=self._parse_int_list(
                gen_cfg.get(
                    "non_retryable_status_codes",
                    list(DEFAULT_NON_RETRYABLE_STATUS_CODES),
                ),
                list(DEFAULT_NON_RETRYABLE_STATUS_CODES),
            ),
            non_retryable_error_keywords=self._parse_string_list_config(
                gen_cfg.get(
                    "non_retryable_error_keywords",
                    list(DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS),
                ),
                list(DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS),
            ),
            capability_options=self._parse_capability_options(provider_item),
            extra={
                **self._parse_provider_extra(adapter_type, provider_item),
                "_retry_errors": gen_cfg.get(
                    "retry_errors", ["limit", "network", "server", "other"]
                ),
                "_retry_interval": gen_cfg.get("retry_interval_ms", 0),
            },
        )

    def _parse_adapter_type(self, provider_item: dict[str, Any]) -> AdapterType | None:
        """Parse and validate the provider template key."""
        adapter_type_str = str(provider_item.get("__template_key") or "").strip()
        if not adapter_type_str:
            return None

        try:
            return AdapterType(adapter_type_str)
        except ValueError:
            logger.warning(
                f"{LOG} 忽略未知适配器类型: {safe_log_text(adapter_type_str)}"
            )
            return None

    def _get_provider_int_override(
        self,
        provider_item: dict[str, Any],
        gen_cfg: dict[str, Any],
        key: str,
        default: int,
        *,
        min_value: int,
    ) -> int:
        """Resolve an integer provider override, using global config by default."""
        global_value = self._coerce_int(
            gen_cfg.get(key, default), default, min_value=min_value
        )
        if key not in provider_item:
            return global_value

        raw_value = provider_item.get(key)
        if raw_value in (None, ""):
            return global_value

        provider_value = self._coerce_int(raw_value, global_value, min_value=0)
        if provider_value <= 0:
            return global_value
        return max(min_value, provider_value)

    def _parse_provider_extra(
        self,
        adapter_type: AdapterType,
        provider_item: dict[str, Any],
    ) -> dict[str, Any]:
        """Collect adapter-specific settings without changing parser code later."""
        extra = dict(ADAPTER_EXTRA_DEFAULTS.get(adapter_type, {}))

        for key in extra:
            if key in provider_item:
                extra[key] = self._normalize_extra_value(provider_item[key])

        for key, value in provider_item.items():
            if key in PROVIDER_COMMON_FIELDS or key.startswith("__"):
                continue
            extra.setdefault(key, self._normalize_extra_value(value))

        if adapter_type == AdapterType.CODEX_OAUTH:
            extra[PROVIDER_ID_FIELD] = provider_item.get(PROVIDER_ID_FIELD)
        return extra

    def _normalize_extra_value(self, value: Any) -> Any:
        """Normalize adapter-specific values before storing them in extra."""
        if isinstance(value, str):
            return value.strip()
        return value

    def _match_adapter_config(
        self,
        provider_configs: list[AdapterConfig],
        model_setting: str,
        *,
        require_listed_model: bool = False,
        model_order: list[str] | None = None,
    ) -> AdapterConfig | None:
        """Resolve one explicit `provider/model` setting against provider configs."""
        if "/" not in model_setting:
            return None
        target_provider_name, target_model = model_setting.split("/", 1)
        target_provider_name = target_provider_name.strip()
        target_model = target_model.strip()
        if not target_model:
            return None
        for cfg in provider_configs:
            if cfg.name != target_provider_name:
                continue
            if (
                require_listed_model
                and cfg.available_models
                and target_model not in cfg.available_models
            ):
                continue
            from ..routing.catalog import model_row

            row = model_row(cfg, target_model)
            capabilities = dict(cfg.capability_options)
            if row.get("aspect_ratios"):
                capabilities["aspect_ratio"] = True
            if row.get("resolutions"):
                capabilities["resolution"] = True
            for flag, capability in (
                ("supports_ratio", "aspect_ratio"),
                ("supports_resolution", "resolution"),
            ):
                if flag in row:
                    capabilities[capability] = row[flag]
            if "references" in row:
                capabilities["image_to_image"] = row["references"] != "none"
            if "text_to_image" in row:
                capabilities["text_to_image"] = row["text_to_image"]
            return replace(
                cfg,
                capability_options=capabilities,
                model=target_model,
                available_models=self._build_model_choices(
                    provider_configs,
                    model_order=model_order,
                ),
            )
        return None

    def _select_adapter_config(
        self,
        provider_configs: list[AdapterConfig],
        model_setting: str,
        *,
        model_order: list[str] | None = None,
    ) -> AdapterConfig | None:
        """Select active provider config and attach full model choices."""
        if matched := self._match_adapter_config(
            provider_configs,
            model_setting,
            model_order=model_order,
        ):
            return matched

        ordered_choices = self._build_model_choices(
            provider_configs,
            model_order=model_order,
        )
        if ordered_choices:
            first_choice = ordered_choices[0]
            if matched := self._match_adapter_config(
                provider_configs,
                first_choice,
                model_order=model_order,
            ):
                logger.info(
                    f"{LOG} 未匹配到当前模型配置，默认使用: {safe_log_text(first_choice)}"
                )
                return matched

        if provider_configs:
            matched_config = provider_configs[0]
            current_model = (
                matched_config.available_models[0]
                if matched_config.available_models
                else ""
            )
            logger.info(
                f"{LOG} 未匹配到当前模型配置，默认使用: {safe_log_text(matched_config.name)}/{safe_log_text(current_model)}"
            )
            return replace(
                matched_config,
                model=current_model,
                available_models=ordered_choices,
            )

        logger.error(f"{LOG} 未找到任何有效的生图模型配置")
        return None

    def _build_model_choices(
        self,
        provider_configs: list[AdapterConfig],
        *,
        model_order: list[str] | None = None,
    ) -> list[str]:
        """Build display model choices in provider/model format respecting `model_order`."""
        natural: list[str] = []
        seen: set[str] = set()
        for cfg in provider_configs:
            provider_name = cfg.name.strip()
            for model in cfg.available_models:
                key = f"{provider_name}/{model}" if provider_name else model
                if key not in seen:
                    seen.add(key)
                    natural.append(key)

        if not model_order:
            return natural

        ordered: list[str] = []
        placed: set[str] = set()
        for key in model_order:
            if key in seen and key not in placed:
                placed.add(key)
                ordered.append(key)
        for key in natural:
            if key not in placed:
                ordered.append(key)
        return ordered

    def _parse_capability_options(
        self, provider_item: dict[str, Any]
    ) -> dict[str, bool]:
        """Parse provider capability options from configuration."""
        raw = provider_item.get("capability_options", [])

        supported_keys = (
            "text_to_image",
            "image_to_image",
            "aspect_ratio",
            "resolution",
        )

        if not isinstance(raw, list):
            logger.warning(f"{LOG} capability_options 配置格式错误，已按空列表处理")
            raw = []

        capability_alias_map = {
            "文生图": "text_to_image",
            "图生图": "image_to_image",
            "宽高比": "aspect_ratio",
            "分辨率": "resolution",
            "text_to_image": "text_to_image",
            "image_to_image": "image_to_image",
            "aspect_ratio": "aspect_ratio",
            "resolution": "resolution",
        }

        selected: set[str] = set()
        for item in raw:
            if not isinstance(item, str):
                continue
            key = capability_alias_map.get(item.strip())
            if key:
                selected.add(key)

        return {key: key in selected for key in supported_keys}

    def _clean_base_url(self, url: str, *, preserve_version_path: bool = False) -> str:
        """Clean a base URL and optionally remove trailing /v1 paths."""
        if not url:
            return ""
        url = url.rstrip("/")
        if preserve_version_path:
            return url
        if "/v1" in url:
            url = url.split("/v1", 1)[0]
        return url.rstrip("/")


__all__ = (
    "ADAPTER_EXTRA_DEFAULTS",
    "PROVIDER_COMMON_FIELDS",
    "ConfigProviderParserMixin",
)
