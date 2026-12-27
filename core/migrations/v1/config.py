"""Normalize released standalone settings before loading business services."""

import json
from typing import Any

from ...config.store import default_page_settings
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


def validate(data):
    defaults = default_page_settings()
    if not defaults.keys() & data.keys():
        raise ValueError("无法识别配置")
    for field, default in defaults.items():
        if field in data and not isinstance(data[field], type(default)):
            raise TypeError(f"{field} 配置格式无效")
    rules = data.get("model_routing", {}).get("model_fallbacks", {})
    if data.get("schema_version") in (1, 2) and (
        not isinstance(rules, dict)
        or not all(
            isinstance(k, str)
            and k.strip()
            and isinstance(v, list)
            and all(isinstance(t, str) and t.strip() for t in v)
            for k, v in rules.items()
        )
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
            raise TypeError("模板或供应商列表格式无效")


def upgrade(data, panel):
    if not default_page_settings().keys() & data.keys():
        raise ValueError("无法识别旧配置")
    for key in ("enable_llm_tool", "generation_task_history"):
        if key not in data and key in panel:
            data[key] = panel[key]
    if isinstance(data.get("enable_llm_tool"), bool):
        data["enable_llm_tool"] = list(ALL_LLM_TOOLS) if data["enable_llm_tool"] else []
    validate(data)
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
    routing = data.get("model_routing", {})
    rules = routing.get("model_fallbacks")
    if isinstance(rules, list):
        mapped = {}
        for rule in rules:
            source, sep, targets = rule.partition("=>")
            if not sep or not source.strip():
                raise ValueError("旧模型回退规则格式无效")
            mapped[source.strip()] = [
                t.strip() for t in targets.split(",") if t.strip()
            ]
        routing["model_fallbacks"] = mapped
    templates = data.get("prompt_templates", {})
    templates.pop("prompt_body_template_match", None)
    for group, kind in (("preset_templates", "preset"), ("personas", "persona")):
        for item in templates.get(group, []):
            for field in ("name", "prompt", "image", "aspect_ratio", "resolution"):
                target = f"{kind}_{field}"
                value = item.pop(field, None)
                if field == "image":
                    reference = item.pop("reference_image", None)
                    value = value or reference
                if value and not item.get(target):
                    item[target] = value
    old = templates.pop("presets", [])
    if not templates.pop("presets_migrated", False) and old:
        rows = templates.setdefault("preset_templates", [])
        known = {str(row.get("preset_name", "")).strip().casefold() for row in rows}
        for entry in old:
            name, sep, content = entry.partition(":")
            name = name.strip()
            if not sep or not name or name.casefold() in known:
                continue
            prompt, ratio, res = parse_legacy_preset_content(content)
            rows.append(
                {
                    "__template_key": "preset",
                    "preset_name": name,
                    "preset_prompt": prompt,
                    "preset_aspect_ratio": normalize_preset_size(ratio),
                    "preset_resolution": normalize_preset_size(res),
                    "preset_image": [],
                }
            )
            known.add(name.casefold())
    data["schema_version"] = 1
    return data
