"""Provider configuration parsing helpers."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any

from astrbot.api import logger

from ..adapters.registry import REGISTRY
from ..adapters.retry import RETRY_KINDS
from ..adapters.scheduling import SCHEDULE_FIELDS, validate_schedule
from ..oauth.codex_oauth import PROVIDER_ID_FIELD
from ..schema.compiler import active_values
from ..shared.constants import (
    DEFAULT_MAX_RETRY_ATTEMPTS,
    DEFAULT_NON_RETRYABLE_ERROR_KEYWORDS,
    DEFAULT_NON_RETRYABLE_STATUS_CODES,
    DEFAULT_TIMEOUT,
)
from ..shared.logging import log_prefix
from ..shared.types import AdapterConfig, AdapterType, ProviderConfig

LOG = log_prefix("Config")


class ConfigProviderParserMixin:
    """Mixin for parsing image provider configuration."""

    def _parse_provider_config(
        self, provider: dict, gen_cfg: dict, logical_defaults: dict
    ) -> ProviderConfig:
        adapter_type = AdapterType(provider["type"])
        definition = REGISTRY[adapter_type]
        provider_item = provider["config"]
        base_url = (
            "" if definition.oauth else str(provider_item.get("base_url") or "").strip()
        )
        proxy = str(provider_item.get("proxy") or "").strip() or None

        validate_schedule(provider_item)
        attempts = self._get_provider_int_override(
            provider_item,
            gen_cfg,
            "max_retry_attempts",
            DEFAULT_MAX_RETRY_ATTEMPTS,
            min_value=0,
        )
        schedule = {
            key: provider_item[key] for key in SCHEDULE_FIELDS if key in provider_item
        }
        schedule["retry_backoff_ms"] = schedule.get("retry_backoff_ms") or gen_cfg.get(
            "interval_ms", 0
        )
        adapter = AdapterConfig(
            type=adapter_type,
            name=provider["name"],
            base_url=self._clean_base_url(
                base_url,
                preserve_version_path=definition.preserve_version_path,
            ),
            api_keys=self._parse_string_list(provider_item.get("api_keys", [])),
            schedule=schedule,
            retry_errors=tuple(gen_cfg.get("failures", RETRY_KINDS)),
            proxy=proxy,
            timeout=self._get_provider_int_override(
                provider_item,
                gen_cfg,
                "timeout",
                DEFAULT_TIMEOUT,
                min_value=1,
            ),
            max_retry_attempts=attempts if definition.policy.retry else 1,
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
            capability_options=self._parse_capability_options(
                provider_item, adapter_type
            ),
            extra=self._parse_provider_extra(adapter_type, provider_item),
        )
        return ProviderConfig(
            id=provider["id"],
            enabled=provider["enabled"],
            adapter=adapter,
            models={m["id"]: m for m in provider["models"]},
            defaults=provider["defaults"],
            logical_defaults=logical_defaults,
            model_cache=provider_item.get("model_cache", []),
        )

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
        fields = REGISTRY[adapter_type].schema["items"]
        active = active_values(fields, provider_item)
        extra = {
            key: deepcopy(value)
            for key, value in active.items()
            if fields[key].get("scope", "adapter") == "adapter"
        }
        if REGISTRY[adapter_type].oauth:
            extra[PROVIDER_ID_FIELD] = provider_item.get(PROVIDER_ID_FIELD)
        return extra

    def _match_adapter_config(
        self,
        provider_configs: list[ProviderConfig],
        model_setting: str,
        *,
        require_listed_model: bool = False,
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
            if require_listed_model and cfg.models and target_model not in cfg.models:
                continue
            from ..routing.catalog import model_row

            row = model_row(cfg, target_model)
            capabilities = dict(cfg.adapter.capability_options)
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
                cfg.adapter,
                capability_options=capabilities,
                model=target_model,
            )
        return None

    def _build_model_choices(
        self,
        provider_configs: list[ProviderConfig],
    ) -> list[str]:
        """Build display model choices in provider/model format."""
        natural: list[str] = []
        seen: set[str] = set()
        for cfg in provider_configs:
            provider_name = cfg.name.strip()
            for model in cfg.models:
                key = f"{provider_name}/{model}" if provider_name else model
                if key not in seen:
                    seen.add(key)
                    natural.append(key)

        return natural

    def _parse_capability_options(
        self, provider_item: dict[str, Any], adapter_type: AdapterType
    ) -> dict[str, bool]:
        """Parse provider capability options from configuration."""
        raw = provider_item.get(
            "capability_options",
            REGISTRY[adapter_type]
            .schema["items"]
            .get("capability_options", {})
            .get("default", []),
        )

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


__all__ = ("ConfigProviderParserMixin",)
