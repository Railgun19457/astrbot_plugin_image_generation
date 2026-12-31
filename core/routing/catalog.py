"""Model metadata. Only allowlisted fields reach tools and service consumers."""

from __future__ import annotations

import re
from dataclasses import replace

from ..adapters.registry import REGISTRY
from ..shared.constants import UNSPECIFIED_OPTION
from .parameters import parameters_for, resolve_parameters
from .size import select_size


class ModelConfigError(ValueError):
    """Invalid model settings reported to the dashboard as a validation error."""


AUTO = {"自动", "auto"}
LISTS = ("aliases", "aspect_ratios", "resolutions")
SWITCHES = (
    "supports_ratio",
    "supports_resolution",
    "supports_pixels",
    "enabled",
    "text_to_image",
    "edit",
    "negative_prompt",
    "gif",
)


def model_row(provider, model, *, sources=None, layer="effective"):
    manual = provider.extra.get("model_profiles", {}).get(model, {})
    if not isinstance(manual, dict):
        raise ModelConfigError("模型配置应为对象")
    remote = next(
        (
            item.get("capabilities", {})
            for item in provider.extra.get("model_cache", [])
            if item.get("id") == model
        ),
        {},
    )
    logical = manual.get("logical_id") or model
    if not isinstance(logical, str):
        raise ModelConfigError("逻辑模型 ID 应为文本")
    shared = provider.extra.get("_logical_defaults", {}).get(
        logical.strip().casefold(), {}
    )
    if layer == "provider":
        shared = {}
    if layer != "effective":
        manual = {}
    remote = {
        key: value
        for key, value in remote.items()
        if key not in ("parameters", "values")
    }
    row = {**remote, **shared, **manual}
    row["values"] = {**shared.get("values", {}), **manual.get("values", {})}
    if sources is not None:
        sources.update({k: "远端发现" for k in remote})
        sources.update({k: "逻辑模型" for k in shared})
        sources.update({k: "本地覆盖" for k in manual})
    for key in ("enabled", "edit", "gif", "negative_prompt", "text_to_image"):
        if remote.get(key) is False and key not in manual:
            row[key] = False
            if sources is not None:
                sources[key] = "远端发现"
    for field in ("max_refs", "min_refs"):
        limit = remote.get(field)
        if type(limit) is int and limit > 0 and field in shared and field not in manual:
            value = shared[field]
            if type(value) is not int:
                raise ModelConfigError("参考图限制须为整数")
            if (field == "max_refs" and (not value or value > limit)) or (
                field == "min_refs" and value < limit
            ):
                row[field] = limit
                if sources is not None:
                    sources[field] = "远端发现"
    for field in ("aspect_ratios", "resolutions", "sizes"):
        if remote.get(field) and shared.get(field) and field not in manual:
            allowed = [v for v in shared[field] if v in remote[field]]
            if not allowed:
                raise ModelConfigError(f"{model} 的 {field} 与远端能力无交集")
            row[field] = allowed
            if sources is not None and allowed != shared[field]:
                sources[field] = "逻辑模型与远端交集"
    if remote.get("references") == "none" and "references" not in manual:
        for key, value in {
            "references": "none",
            "edit": False,
            "min_refs": 0,
            "max_refs": 0,
        }.items():
            row[key] = value
            if sources is not None:
                sources[key] = "远端发现"
    return row


def profiles(providers, *, layer="effective"):
    result = {}
    for provider in providers:
        rows = provider.extra.get("model_profiles", {})
        if not isinstance(rows, dict):
            raise ModelConfigError("model_profiles 应为按模型 ID 索引的对象")
        for model in provider.available_models:
            key = f"{provider.name}/{model}" if provider.name else model
            sources = {}
            row = model_row(provider, model, sources=sources, layer=layer)
            if not isinstance(row, dict):
                raise ModelConfigError(f"{key} 模型配置应为对象")
            definition = REGISTRY[provider.type]
            traits = definition.describe(provider.extra, model)
            try:
                data = parameters_for(definition, provider, row, traits)
                data["policy"] = definition.policy.restrict(
                    provider.extra.get("execution", {})
                )
            except (ValueError, TypeError, KeyError) as exc:
                raise ModelConfigError(f"{key} 参数声明无效: {exc}") from exc
            data["provider_id"] = provider.extra.get("provider_id", "")
            data["_traits"] = traits
            data["_definition"] = definition
            sizes = row.get("sizes", [])
            if not isinstance(sizes, list) or not all(
                isinstance(s, str)
                and re.fullmatch(r"[1-9]\d{0,4}[×xX*][1-9]\d{0,4}", s)
                for s in sizes
            ):
                raise ModelConfigError(f"{key} 原生尺寸应为 1024x1024 等格式")
            data["sizes"] = [
                s.lower().replace("×", "x").replace("*", "x") for s in sizes
            ]
            native = definition.native
            data["native"] = native and row.get("supports_pixels", True)
            default = (
                str(row.get("default_size") or "")
                .replace("×", "x")
                .replace("*", "x")
                .lower()
            )
            mode = row.get(
                "size_policy",
                "nearest",
            )
            if mode not in ("nearest", "strict", "fixed"):
                raise ModelConfigError(f"{key} 未知尺寸策略")
            data.update(default_size=default, size_policy=mode)
            for field in LISTS:
                values = row.get(field, [])
                if not isinstance(values, list) or not all(
                    isinstance(v, str) and v.strip() for v in values
                ):
                    raise ModelConfigError(f"{key} {field} 应为非空字符串列表")
                data[field] = [v.strip() for v in values]
            # Older forms allowed pixel pairs to be entered as resolution tiers.
            if native:
                for value in data["resolutions"][:]:
                    if re.fullmatch(r"\d+[×xX*]\d+", value):
                        data["resolutions"].remove(value)
                        size = value.lower().replace("×", "x").replace("*", "x")
                        if size not in data["sizes"]:
                            data["sizes"].append(size)
                for size in data["sizes"]:
                    w, h = map(int, size.split("x"))
                    if min(w, h) < 16 or max(w, h) > 16384 or w * h > 40000000:
                        raise ModelConfigError(f"{key} 原生尺寸超出允许范围")
                if default:
                    if not re.fullmatch(r"[1-9]\d{0,4}x[1-9]\d{0,4}", default):
                        raise ModelConfigError(f"{key} 默认尺寸格式无效")
                    w, h = map(int, default.split("x"))
                    if min(w, h) < 16 or max(w, h) > 16384 or w * h > 40000000:
                        raise ModelConfigError(f"{key} 默认尺寸超出允许范围")
                if default and data["sizes"] and default not in data["sizes"]:
                    raise ModelConfigError(f"{key} 默认尺寸必须在原生尺寸列表内")
                if mode == "fixed" and not data["sizes"] and not default:
                    raise ModelConfigError(f"{key} 固定模式需填写原生尺寸")
            for field in ("display_name",):
                if not isinstance(row.get(field, ""), str):
                    raise ModelConfigError(f"{key} {field} 应为文本")
                data[field] = row.get(field, "")[:500]
            for field in ("min_refs", "max_refs", "priority"):
                value = row.get(field, 0)
                if type(value) is not int or value < 0:
                    raise ModelConfigError(f"{key} {field} 应为非负整数")
                data[field] = value
            for field in SWITCHES:
                if field in row and type(row[field]) is not bool:
                    raise ModelConfigError(f"{key} {field} 应为布尔值")
            caps = provider.capability_options
            refs = row.get(
                "references", "optional" if caps.get("image_to_image") else "none"
            )
            if refs not in ("none", "optional", "required"):
                raise ModelConfigError(f"{key} 参考图模式无效")
            if refs == "none":
                data["min_refs"] = data["max_refs"] = 0
                if (
                    not row.get("text_to_image", caps.get("text_to_image", False))
                    and row.get("enabled", True)
                    and ("text_to_image" in row or "references" in row)
                ):
                    raise ModelConfigError(f"{key} 至少启用文生图或图生图")
            if refs == "required":
                data["min_refs"] = max(1, data["min_refs"])
            if (data["max_refs"] and data["max_refs"] < data["min_refs"]) or (
                refs == "none" and (data["min_refs"] or row.get("edit"))
            ):
                raise ModelConfigError(f"{key} 参考图限制冲突")
            data.update(
                references=refs,
                supports_ratio=row.get(
                    "supports_ratio",
                    bool(data["aspect_ratios"] or caps.get("aspect_ratio")),
                ),
                supports_resolution=row.get(
                    "supports_resolution",
                    bool(data["resolutions"] or caps.get("resolution")),
                ),
                edit=refs != "none" and row.get("edit", traits.get("edit", False)),
                text_to_image=row.get(
                    "text_to_image", caps.get("text_to_image", False)
                ),
                enabled=provider.extra.get("provider_enabled", True)
                and row.get("enabled", True),
                gif=row.get("gif", traits.get("gif", False)),
            )
            for size in [*data["sizes"], *([default] if default and native else [])]:
                definition.sizes.check(*map(int, size.split("x")))
            if "max_refs" in traits and refs != "none":
                limit = traits["max_refs"]
                if data["max_refs"] > limit or data["min_refs"] > limit:
                    raise ModelConfigError(f"{key} 最多支持 {limit} 张参考图")
                data["max_refs"] = data["max_refs"] or limit
            for flag in ("edit", "gif"):
                if traits.get(flag) is False and data[flag]:
                    raise ModelConfigError(f"{key} 当前模式不支持 {flag}")
            manual = rows.get(model, {})
            data["capability_sources"] = {
                field: sources.get(field, "供应商默认")
                for field in (
                    "priority",
                    "enabled",
                    "min_refs",
                    "max_refs",
                    "references",
                    "text_to_image",
                    "edit",
                    "negative_prompt",
                    "gif",
                    "aspect_ratios",
                    "resolutions",
                    "sizes",
                )
            }
            logical = manual.get("logical_id") or model
            if not isinstance(logical, str) or not logical.strip():
                raise ModelConfigError(f"{key} 逻辑模型 ID 无效")
            data["logical_id"] = logical.strip()
            if not provider.api_keys and definition.requires_key:
                data["_unavailable"] = "未配置 API Key"
            result[key] = data
    return result


def dashboard_catalog(providers):
    """Expose only capability fields, with each editor's inherited values."""
    fields = (
        "enabled",
        "priority",
        "text_to_image",
        "references",
        "min_refs",
        "max_refs",
        "edit",
        "gif",
        "aspect_ratios",
        "resolutions",
        "sizes",
        "default_size",
        "supports_ratio",
        "supports_resolution",
        "size_policy",
        "capability_sources",
        "negative_prompt",
        "parameter_schema",
        "policy",
    )

    def public(row):
        return {
            **{k: row[k] for k in fields},
            "supports_pixels": row["native"],
            "dynamic_parameters": row["_definition"].dynamic_parameters,
            "limits": vars(row["_definition"].sizes).copy(),
            "defaults": row["_defaults"],
        }

    result = {}
    for provider in providers:
        for model in provider.available_models:
            single = replace(provider, available_models=[model])
            key = f"{provider.name}/{model}" if provider.name else model
            layers = {}
            for layer in ("provider", "inherited", "effective"):
                try:
                    layers[layer] = public(profiles([single], layer=layer)[key])
                except ModelConfigError as exc:
                    # A local override can make an otherwise invalid default valid.
                    if layer == "effective":
                        layers["error"] = str(exc)
            result[key] = layers
    return result


def channels(catalog, choice):
    if not choice:
        return []
    name = choice.casefold()
    exact = [key for key in catalog if key.casefold() == name]
    if exact:
        return exact
    groups = {
        row["logical_id"].casefold()
        for row in catalog.values()
        if name
        in {
            s.casefold()
            for s in (row["logical_id"], row["display_name"], *row["aliases"])
        }
    }
    if len(groups) > 1:
        raise ModelConfigError(f"模型「{choice}」存在歧义，请指定供应商/模型")
    return _ordered_channels(catalog, groups)


def _ordered_channels(catalog, groups):
    return sorted(
        (
            k
            for k, p in catalog.items()
            if p["enabled"] and p["logical_id"].casefold() in groups
        ),
        key=lambda k: -catalog[k]["priority"],
    )


def route_keys(catalog, choice):
    """Resolve configured IDs without accepting a display name or alias."""
    if not choice:
        return []
    exact = next((k for k in catalog if k.casefold() == choice.casefold()), None)
    if exact is not None:
        return [exact] if catalog[exact]["enabled"] else []
    return _ordered_channels(catalog, {choice.casefold()})


def incompatible(
    profile,
    count,
    gif,
    ratio,
    resolution,
    *,
    edit=False,
    pixels="",
    negative_prompt=None,
    parameters=None,
    llm=False,
):
    try:
        _, values = resolve_parameters(
            profile, negative_prompt, {} if parameters is None else parameters, llm=llm
        )
        definition = profile.get("_definition")
        if definition and definition.validate_parameters:
            definition.validate_parameters(profile["_traits"], count, values)
    except ValueError as exc:
        return str(exc)
    if not profile["enabled"]:
        return "模型已停用"
    if edit and (not count or not profile["edit"]):
        return "编辑需要参考图和支持编辑的模型"
    if count and profile["references"] == "none":
        return "模型不接受参考图"
    if (
        (not count and profile["references"] == "required")
        or (count and count < profile["min_refs"])
        or (profile["max_refs"] and count > profile["max_refs"])
    ):
        return "参考图数量不满足模型限制"
    if not count and not profile["text_to_image"]:
        return "模型不支持文生图"
    if gif and not profile["gif"]:
        return "模型不支持 GIF"
    try:
        select_size(profile, ratio, resolution, pixels)
    except ValueError as exc:
        return str(exc)
    if pixels or (profile["native"] and profile["size_policy"] == "fixed"):
        return ""
    for value, field in ((ratio, "aspect_ratios"), (resolution, "resolutions")):
        support = (
            "supports_ratio" if field == "aspect_ratios" else "supports_resolution"
        )
        if value and value != UNSPECIFIED_OPTION and not profile[support]:
            return "模型不支持指定宽高比或分辨率"
        if (
            value
            and value != UNSPECIFIED_OPTION
            and profile[field]
            and value not in profile[field]
        ):
            return f"尺寸不支持，可用值: {', '.join(profile[field])}"
    return ""


def fallback_plan(catalog, primary, settings):
    """Ordered channel keys shared by preview and the execution plan."""
    policy = catalog.get(primary, {}).get("policy", {})
    seen = {primary}
    group = catalog[primary]["logical_id"].casefold() if primary in catalog else None
    if (
        settings.enable_cross_channel_retry
        and group
        and policy.get("cross_channel", True)
    ):
        for k in route_keys(catalog, group):
            if k not in seen and catalog[k]["policy"]["target"]:
                seen.add(k)
                yield k, "cross_channel"
    if settings.enable_fallback_models and policy.get("fallback", True):
        rules = {k.casefold(): v for k, v in settings.model_fallbacks.items()}
        chain = (
            rules.get(primary.casefold())
            or (rules.get(group) if group else None)
            or settings.fallback_models
        )
        for choice in chain:
            keys = route_keys(catalog, choice)
            # Eligibility depends on the request and adapter readiness at execution.
            for k in keys:
                if (
                    not catalog[k]["policy"]["target"]
                    or k in seen
                    or catalog[k]["logical_id"].casefold() == group
                ):
                    continue
                seen.add(k)
                yield k, "fallback"


def switch_reason(reason, group, attempted, settings):
    """Only an actual attempt consumes a logical model's first channel."""
    if reason == "cross_channel" or (attempted and attempted[-1] == group):
        return "cross_channel" if settings.enable_cross_channel_retry else None
    if not settings.enable_cross_channel_retry and group in attempted:
        return None
    return "fallback"
