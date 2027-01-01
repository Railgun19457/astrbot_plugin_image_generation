"""Configuration content validation helpers."""

from __future__ import annotations

import copy
from typing import Any

from ..adapters.retry import RETRY_KINDS
from .schema import default_page_settings


def validate_settings(data):
    if not isinstance(data, dict):
        raise ValueError("配置必须是对象")
    if (
        "api_providers" in data
        or "model_routing" in data
        or "generation_task_history" in data
    ):
        raise ValueError("配置结构与版本不一致，请使用正式版备份")
    defaults = default_page_settings()
    if not data.keys() & defaults.keys():
        raise ValueError("无法识别配置")
    for key, value in defaults.items():
        if key in data and not isinstance(data[key], type(value)):
            raise ValueError(f"{key} 配置格式无效")
    from ..schema.compiler import validate_value

    for field, default in defaults["history"].items():
        meta = (
            {"type": "bool"}
            if isinstance(default, bool)
            else {"type": "int", "min": int(field == "limit")}
        )
        validate_value(
            f"history.{field}", meta, data.get("history", {}).get(field, default)
        )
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
        data.get("providers", []),
        *(
            data.get("prompt_templates", {}).get(k, [])
            for k in ("preset_templates", "personas")
        ),
    ]:
        if not isinstance(rows, list) or any(
            not isinstance(item, dict) for item in rows
        ):
            raise ValueError("模板或供应商列表格式无效")

    for group in ("preset_templates", "personas"):
        for index, template in enumerate(
            data.get("prompt_templates", {}).get(group, [])
        ):
            if template.get("negative_prompt") is not None and not isinstance(
                template["negative_prompt"], str
            ):
                raise ValueError(f"{group}[{index}].negative_prompt 应为文本")
            if not isinstance(template.get("parameters", {}), dict):
                raise ValueError(f"{group}[{index}].parameters 应为对象")
    from .providers import validate_providers

    validate_providers(data.get("providers", []))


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
    settings = _merge_defaults(default_page_settings(), data)
    for provider in settings["providers"]:
        for model in provider["models"]:
            model.setdefault("parameters", {})
            model.setdefault("capabilities", {})
    return settings
