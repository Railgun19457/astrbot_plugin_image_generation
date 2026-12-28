"""Normalize released standalone settings before loading business services."""

import json
from typing import Any

from astrbot.api import logger

from ...config.schema import SETTINGS_VERSION, default_page_settings
from ...shared.constants import ALL_LLM_TOOLS, DEFAULT_DAILY_LIMIT_COUNT
from ...templates.prompts import normalize_preset_size


def parse_legacy_preset_content(content: Any) -> tuple[str, str, str]:
    """Parse legacy ``名称:内容`` preset content into structured fields.

    Only the hidden legacy preset list uses this format; every other entry
    point writes structured preset fields directly.

    Args:
        content: Legacy preset content, either a plain prompt or a JSON object
            with ``prompt``, ``aspect_ratio`` and ``resolution`` fields.

    Returns:
        Prompt text, aspect ratio, and resolution. Unparsable JSON keeps the
        raw content as the prompt so no preset is silently dropped.
    """
    raw_content = str(content or "").strip()
    if not raw_content.startswith("{"):
        return raw_content, "", ""

    try:
        preset_data = json.loads(raw_content)
    except json.JSONDecodeError:
        return raw_content, "", ""

    if not isinstance(preset_data, dict):
        return raw_content, "", ""

    return (
        str(preset_data.get("prompt", "") or "").strip(),
        str(preset_data.get("aspect_ratio", "") or "").strip(),
        str(preset_data.get("resolution", "") or "").strip(),
    )


def _upgrade_limits(data):
    limits = data.get("user_limits", {})
    enabled = limits.pop("enable_daily_limit", False)
    count = limits.pop("daily_limit_count", None)
    if not limits.pop("daily_limits_migrated", False):
        if enabled:
            limits["enable_group_daily_limit"] = True
        if count is not None and (
            enabled
            or limits.get("group_daily_limit_count", DEFAULT_DAILY_LIMIT_COUNT)
            == DEFAULT_DAILY_LIMIT_COUNT
        ):
            limits["group_daily_limit_count"] = max(1, int(count))


def _upgrade_templates(data):
    templates = data.get("prompt_templates", {})
    templates.pop("prompt_body_template_match", None)
    for group, kind in (("preset_templates", "preset"), ("personas", "persona")):
        for item in templates.get(group, []):
            item.pop("__template_key", None)
            for field in ("name", "prompt", "image", "aspect_ratio", "resolution"):
                value = item.pop(f"{kind}_{field}", None) or item.get(field)
                if field == "image":
                    reference = item.pop("reference_image", None)
                    value = value or reference
                if value is not None:
                    item[field] = value
    old = templates.pop("presets", [])
    if not templates.pop("presets_migrated", False) and old:
        rows = templates.setdefault("preset_templates", [])
        known = {str(row.get("name", "")).strip().casefold() for row in rows}
        for entry in old:
            name, sep, content = entry.partition(":")
            name = name.strip()
            if not sep or not name or name.casefold() in known:
                continue
            prompt, ratio, res = parse_legacy_preset_content(content)
            rows.append(
                {
                    "name": name,
                    "prompt": prompt,
                    "aspect_ratio": normalize_preset_size(ratio),
                    "resolution": normalize_preset_size(res),
                    "image": [],
                }
            )
            known.add(name.casefold())


def _strings(value):
    if not isinstance(value, list):
        return []
    return [text for item in value if isinstance(item, str) and (text := item.strip())]


def _fallback_rules(raw):
    """Keep the last valid rule for each source, as in the released parser."""
    pairs = []
    if isinstance(raw, dict):
        pairs.extend(raw.items())
    else:
        for rule in _strings(raw):
            source, sep, targets = rule.partition("=>")
            if sep:
                pairs.append((source, targets.split(",")))
    rules = {}
    for source, targets in pairs:
        chain = _strings(targets)
        if isinstance(source, str) and source.strip() and chain:
            source = source.strip()
            rules[source.casefold()] = (source, chain)
    return dict(rules.values())


def _upgrade_routing(data):
    old = data.pop("model_routing", {})
    default = str(data.get("generation", {}).pop("model", "") or "").strip()
    order = _strings(old.get("model_order"))
    providers = data.get("api_providers", [])
    # Released builds allowed an explicit default outside the discovery list.
    name, _, model_id = default.partition("/")
    name, model_id = name.strip(), model_id.strip()
    if model_id:
        for provider in providers:
            if str(provider.get("name") or "").strip() == name:
                models = _strings(provider.get("available_models"))
                if model_id not in models:
                    models.append(model_id)
                    provider["available_models"] = models
                default = f"{name}/{model_id}" if name else model_id
                break
    groups = {}
    available = set()
    for provider in providers:
        # Before routing enforced capabilities, omitted options allowed text prompts.
        provider.setdefault("capability_options", ["文生图"])
        name = str(provider.get("name") or "").strip()
        for model in _strings(provider.get("available_models")):
            key = f"{name}/{model}" if name else model
            available.add(key)
            groups.setdefault(model.casefold(), []).append((key, provider, model))
    if default and default not in available and default.casefold() not in groups:
        logger.warning("[ImageGen] 旧全局默认模型已失效，将按原渠道顺序选择可用模型")
        default = ""
    if order:
        ranks = {}
        for key in order:
            ranks.setdefault(key, len(ranks))
        if not default:
            default = next((key for key in ranks if key in available), "")
        for rows in groups.values():
            if len(rows) < 2:
                continue
            for key, provider, model in rows:
                if key in ranks:
                    profile = provider.setdefault("model_profiles", {}).setdefault(
                        model, {}
                    )
                    profile["priority"] = len(ranks) - ranks[key]
    data["routing"] = {"default_model": default, "routes": {}}
    failover = default_page_settings()["failover"]
    channel = failover["cross_channel"]
    model = failover["cross_model"]
    channel["enabled"] = old.get("enable_cross_channel_retry", channel["enabled"])
    model["enabled"] = old.get("enable_fallback_models", model["enabled"])
    model["defaults"] = _strings(old.get("fallback_models"))
    model["overrides"] = _fallback_rules(old.get("model_fallbacks"))
    data["failover"] = failover


def upgrade(data, panel):
    """Convert the last released, unversioned settings directly to schema 1."""
    legacy = {"generation_task_history", "model_routing"}
    if not ((default_page_settings().keys() | legacy) & data.keys()):
        raise ValueError("无法识别旧配置")
    for key in ("enable_llm_tool", "generation_task_history"):
        if key not in data and key in panel:
            data[key] = panel[key]
    if isinstance(data.get("enable_llm_tool"), bool):
        data["enable_llm_tool"] = list(ALL_LLM_TOOLS) if data["enable_llm_tool"] else []
    _upgrade_limits(data)
    _upgrade_templates(data)
    _upgrade_routing(data)
    runtime = data.get("generation_runtime", {})
    retry = default_page_settings()["retry"]
    retry["max_attempts"] = max(
        1, int(runtime.pop("max_retry_attempts", retry["max_attempts"]))
    )
    for key in ("non_retryable_status_codes", "non_retryable_error_keywords"):
        if key in runtime:
            retry[key] = runtime.pop(key)
    data["retry"] = retry
    history = dict(data.pop("generation_task_history", {}))
    for key, field in (
        ("enable_generation_task_history", "enabled"),
        ("generation_task_history_limit", "limit"),
        ("generation_task_history_retention_days", "retention_days"),
    ):
        if key in history:
            history[field] = history.pop(key)
    data["history"] = history
    data["schema_version"] = SETTINGS_VERSION
    return data
