"""Configuration content validation helpers."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from astrbot.api import logger

from ..adapters.retry import RETRY_KINDS
from ..shared.logging import log_prefix
from .schema import default_page_settings

LOG = log_prefix("Config")
# Key written by the dashboard template_list editor for every template entry.
TEMPLATE_KEY_FIELD = "__template_key"

SCHEMA_DEFAULT_FACTORIES: dict[str, Any] = {
    "int": int,
    "float": float,
    "bool": bool,
    "string": str,
    "text": str,
    "list": list,
    "file": list,
    "template_list": list,
}

MIN_NUMBER_VALUES: dict[str, int | float] = {
    "api_providers.*.timeout": 0,
    "api_providers.*.max_retry_attempts": 0,
    "api_providers.*.async_poll_interval": 1,
    "api_providers.*.async_poll_timeout": 1,
    "generation_runtime.timeout": 1,
    "retry.max_attempts": 1,
    "retry.non_retryable_status_codes": 100,
    "retry.non_retryable_status_codes.*": 100,
    "generation_runtime.max_concurrent_tasks": 1,
    "generation_runtime.max_running_generation_tasks": 1,
    "generation_runtime.max_queued_generation_tasks": 1,
    "history.limit": 1,
    "history.retention_days": 0,
    "history.persisted_image_limit": 0,
    "history.resume_task_max_age_minutes": 0,
    "generation.default_image_count": 1,
    "generation.max_image_count": 1,
    "generation.max_images_per_message": 1,
    "user_limits.rate_limit_seconds": 0,
    "user_limits.max_image_size_mb": 1,
    "user_limits.group_daily_limit_count": 1,
    "user_limits.user_daily_limit_count": 1,
    "safety_audit.prompt_audit.max_retry_attempts": 1,
    "safety_audit.image_audit.max_retry_attempts": 1,
}


def validate_settings(data):
    if not isinstance(data, dict):
        raise ValueError("配置必须是对象")
    if "model_routing" in data or "generation_task_history" in data:
        raise ValueError("配置结构与版本不一致，请使用正式版备份")
    defaults = default_page_settings()
    if not data.keys() & defaults.keys():
        raise ValueError("无法识别配置")
    for key, value in defaults.items():
        if key in data and not isinstance(data[key], type(value)):
            raise ValueError(f"{key} 配置格式无效")
    retry = data.get("retry", {})
    attempts = retry.get("max_attempts", defaults["retry"]["max_attempts"])
    if type(attempts) is not int or attempts < 1:
        raise ValueError("原地尝试次数应为正整数")
    delay = retry.get("interval_ms", 0)
    kinds = retry.get("failures", [])
    if (
        type(delay) != int
        or not 0 <= delay <= 60000
        or not isinstance(kinds, list)
        or any(k not in RETRY_KINDS for k in kinds)
    ):
        raise ValueError("重试间隔或条件无效")
    if any(not isinstance(row, dict) for row in data.get("shortcuts", [])):
        raise ValueError("快捷指令条目格式无效")
    routing = data.get("routing", {})
    if not isinstance(routing.get("default_model", ""), str) or not isinstance(
        routing.get("routes", {}), dict
    ):
        raise ValueError("模型路由格式无效")
    failover = data.get("failover", {})
    for key in ("cross_channel", "cross_model"):
        if not isinstance(failover.get(key, {}), dict):
            raise ValueError(f"{key} 配置格式无效")
    defaults_chain = failover.get("cross_model", {}).get("defaults", [])
    if not isinstance(defaults_chain, list) or not all(
        isinstance(k, str) and k.strip() for k in defaults_chain
    ):
        raise ValueError("默认回退列表无效")
    rules = failover.get("cross_model", {}).get("overrides", {})
    if not isinstance(rules, dict) or not all(
        isinstance(k, str)
        and k.strip()
        and isinstance(v, list)
        and all(isinstance(t, str) and t.strip() for t in v)
        for k, v in rules.items()
    ):
        raise ValueError("模型回退规则无效")
    for rows in [
        data.get("api_providers", []),
        *(
            data.get("prompt_templates", {}).get(k, [])
            for k in ("preset_templates", "personas")
        ),
    ]:
        if not isinstance(rows, list) or any(
            not isinstance(item, dict) for item in rows
        ):
            raise ValueError("模板或供应商列表格式无效")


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


def normalize_settings(data):
    validate_settings(data)
    return _merge_defaults(default_page_settings(), data)


class ConfigValidator:
    """Validate supported config values with schema metadata."""

    def __init__(self, schema: Mapping[str, Any] | None):
        self._schema = schema if isinstance(schema, Mapping) else {}

    def validate(self, config: dict[str, Any]) -> bool:
        """Validate config values in place and return whether anything changed."""
        if not self._schema:
            return False

        changed = self._validate_object(config, self._schema, path="")
        if changed:
            logger.info(f"{LOG} 已校验并修正不合理配置值")
        return changed

    def _validate_object(
        self,
        raw: Any,
        schema: Mapping[str, Any],
        *,
        path: str,
    ) -> bool:
        if not isinstance(raw, dict):
            return False

        changed = False
        for key, meta in schema.items():
            if key not in raw:
                continue
            value_changed, value = self._validate_value(
                raw[key],
                meta,
                path=self._join_path(path, key),
            )
            if value_changed:
                raw[key] = value
                changed = True
        return changed

    def _validate_value(
        self,
        raw: Any,
        meta: Any,
        *,
        path: str,
    ) -> tuple[bool, Any]:
        if not isinstance(meta, Mapping):
            return False, raw

        meta_type = str(meta.get("type") or "")
        if meta_type == "object":
            items = meta.get("items")
            if isinstance(raw, dict) and isinstance(items, Mapping):
                return self._validate_object(raw, items, path=path), raw
            return True, self._schema_default(meta)

        if meta_type == "template_list":
            return self._validate_template_list(raw, meta, path=path)

        return self._validate_leaf_value(raw, meta, path=path)

    def _validate_template_list(
        self,
        raw: Any,
        meta: Mapping[str, Any],
        *,
        path: str,
    ) -> tuple[bool, Any]:
        if not isinstance(raw, list):
            return True, self._schema_default(meta)

        templates = meta.get("templates")
        if not isinstance(templates, Mapping):
            return False, raw

        changed = False
        validated_items: list[Any] = []
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                changed = True
                continue

            template_key = str(item.get(TEMPLATE_KEY_FIELD) or "").strip()
            template_meta = templates.get(template_key)
            if not isinstance(template_meta, Mapping):
                changed = True
                continue

            item_schema = template_meta.get("items")
            if not isinstance(item_schema, Mapping):
                validated_items.append(item)
                continue

            item_changed = self._validate_object(
                item,
                item_schema,
                path=f"{path}[{index}]",
            )
            changed |= item_changed
            validated_items.append(item)

        if len(validated_items) != len(raw):
            changed = True
        return changed, validated_items

    def _validate_leaf_value(
        self,
        raw: Any,
        meta: Mapping[str, Any],
        *,
        path: str,
    ) -> tuple[bool, Any]:
        default = self._schema_default(meta)
        meta_type = str(meta.get("type") or "")
        value = self._coerce_schema_value(raw, meta_type, default)
        changed = value != raw

        if meta_type == "list" and meta.get("items_type") == "int":
            value, list_changed = self._validate_int_list(value, default, path)
            changed |= list_changed
        else:
            value, options_changed = self._validate_options(value, meta, default)
            changed |= options_changed

        value, range_changed = self._validate_number_minimum(value, path, default)
        changed |= range_changed
        return changed, value

    def _coerce_schema_value(self, raw: Any, meta_type: str, default: Any) -> Any:
        if meta_type == "int":
            return self._coerce_number(raw, default, int)
        if meta_type == "float":
            return self._coerce_number(raw, default, float)
        if meta_type == "bool":
            return self._coerce_bool(raw, default)
        if meta_type in {"string", "text"}:
            return raw if isinstance(raw, str) else default if raw is None else str(raw)
        if meta_type == "file":
            return self._coerce_file_value(raw, default)
        if meta_type == "list":
            return copy.deepcopy(raw) if isinstance(raw, list) else default
        return copy.deepcopy(raw)

    def _coerce_number(self, raw: Any, default: Any, parser: Any) -> Any:
        if isinstance(raw, bool):
            return default
        try:
            return parser(raw)
        except (TypeError, ValueError):
            return default

    def _coerce_bool(self, raw: Any, default: bool) -> bool:
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            normalized = raw.strip().lower()
            if normalized in {"true", "1", "yes", "on"}:
                return True
            if normalized in {"false", "0", "no", "off", ""}:
                return False
        return default

    def _coerce_file_value(self, raw: Any, default: Any) -> list[Any]:
        if isinstance(raw, list):
            return copy.deepcopy(raw)
        if isinstance(raw, str) and raw.strip():
            return [raw.strip()]
        return default

    def _validate_options(
        self,
        value: Any,
        meta: Mapping[str, Any],
        default: Any,
    ) -> tuple[Any, bool]:
        options = meta.get("options")
        if not isinstance(options, list):
            return value, False

        option_set = set(options)
        if isinstance(value, list):
            filtered = [item for item in value if item in option_set]
            if filtered:
                return filtered, filtered != value
            return copy.deepcopy(default), value != default

        if value in option_set:
            return value, False
        return copy.deepcopy(default), value != default

    def _validate_int_list(
        self,
        values: list[Any],
        default: Any,
        path: str,
    ) -> tuple[list[int], bool]:
        """Coerce and validate list items as integers."""
        result: list[int] = []
        changed = False
        for index, item in enumerate(values):
            if isinstance(item, bool):
                changed = True
                continue
            try:
                parsed = int(item)
            except (TypeError, ValueError):
                changed = True
                continue
            parsed, min_changed = self._validate_number_minimum(
                parsed,
                f"{path}[{index}]",
                None,
            )
            if min_changed or parsed is None:
                changed = True
                continue
            if parsed in result:
                changed = True
                continue
            result.append(parsed)
            changed |= parsed != item
        if result:
            return result, changed or result != values
        fallback = copy.deepcopy(default) if isinstance(default, list) else []
        return fallback, values != fallback

    def _validate_number_minimum(
        self,
        value: Any,
        path: str,
        default: Any,
    ) -> tuple[Any, bool]:
        if not isinstance(value, int | float) or isinstance(value, bool):
            return value, False

        min_value = self._number_minimum_for_path(path)
        if min_value is None:
            return value, False

        if value < min_value:
            return copy.deepcopy(default), value != default
        return value, False

    def _number_minimum_for_path(self, path: str) -> int | float | None:
        if path in MIN_NUMBER_VALUES:
            return MIN_NUMBER_VALUES[path]
        normalized_path = self._normalize_template_list_path(path)
        if normalized_path in MIN_NUMBER_VALUES:
            return MIN_NUMBER_VALUES[normalized_path]
        return None

    def _normalize_template_list_path(self, path: str) -> str:
        parts = path.split(".")
        normalized_parts = []
        for part in parts:
            bracket_index = part.find("[")
            if bracket_index >= 0:
                if part[:bracket_index]:
                    normalized_parts.append(part[:bracket_index])
                normalized_parts.append("*")
            else:
                normalized_parts.append(part)
        return ".".join(part for part in normalized_parts if part)

    def _schema_default(self, meta: Any) -> Any:
        if not isinstance(meta, Mapping):
            return None

        meta_type = str(meta.get("type") or "")
        if meta_type == "object":
            items = meta.get("items")
            if not isinstance(items, Mapping):
                return {}
            return {key: self._schema_default(value) for key, value in items.items()}

        if "default" in meta:
            return copy.deepcopy(meta["default"])

        default_factory = SCHEMA_DEFAULT_FACTORIES.get(meta_type)
        return default_factory() if default_factory else None

    def _join_path(self, base: str, key: str) -> str:
        return f"{base}.{key}" if base else key
