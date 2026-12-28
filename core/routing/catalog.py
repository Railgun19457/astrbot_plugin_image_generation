"""Model metadata. Only allowlisted fields reach tools and service consumers."""

from __future__ import annotations

import math
import re
from dataclasses import replace

from ..shared.constants import RESOLUTION_1K_MAP, RESOLUTION_2K_MAP, UNSPECIFIED_OPTION
from ..shared.types import AdapterType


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
    "gif",
)


def image_size(ratio, resolution):
    ratio = ratio if ratio and ratio != UNSPECIFIED_OPTION else "1:1"
    table = RESOLUTION_2K_MAP if resolution == "2K" else RESOLUTION_1K_MAP
    if ratio in table:
        width, height = map(int, table[ratio].split("x"))
    else:
        a, b = map(int, ratio.split(":"))
        edge = 2048 if resolution == "2K" else 1024
        width, height = (max(1, round(edge * i / max(a, b))) for i in (a, b))
    scale = {"4K": 4, "1.5K": 1.5}.get(resolution, 1)
    return int(width * scale), int(height * scale)


def extension_defaults(row):
    result = {}
    specs = row.get("parameters", {})
    if not isinstance(specs, dict):
        raise ModelConfigError("模型 parameters 应为对象")
    for key, spec in specs.items():
        if not re.fullmatch(
            r"seed|negative_prompt|steps|cfg_scale|sampler|quality|output_format|extra_[a-z0-9_]+",
            key,
        ) or not isinstance(spec, dict):
            raise ModelConfigError("非法模型扩展参数")
        kind = spec.get("type")
        value = spec.get("default")
        if type(value) not in {
            "int": (int,),
            "number": (int, float),
            "string": (str,),
            "bool": (bool,),
        }.get(kind, ()):
            raise ModelConfigError(f"{key} 默认值类型错误")
        if "enum" in spec and (
            not isinstance(spec["enum"], list) or value not in spec["enum"]
        ):
            raise ModelConfigError(f"{key} 不在允许的枚举中")
        if kind in ("int", "number") and not spec.get(
            "min", value
        ) <= value <= spec.get("max", value):
            raise ModelConfigError(f"{key} 超出允许范围")
        result[key] = value
    return result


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
    row = {**remote, **shared, **manual}
    if sources is not None:
        sources.update({k: "远端发现" for k in remote})
        sources.update({k: "逻辑模型" for k in shared})
        sources.update({k: "本地覆盖" for k in manual})
    for key in ("enabled", "edit", "gif", "text_to_image"):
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
            data = {"parameters": list(extension_defaults(row))}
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
            native = provider.type in {
                AdapterType.CUSTOM_HTTP,
                AdapterType.OPENAI,
                AdapterType.NOVELAI,
            }
            if provider.type == AdapterType.NOVELAI:
                data["_novelai"] = True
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
            if provider.type == AdapterType.NOVELAI:
                from ..shared.resolution import (
                    parse_pixel_resolution,
                    validate_novelai_pixel_size,
                )

                for size in [*data["sizes"], *([default] if default else [])]:
                    dims = parse_pixel_resolution(size)
                    if not dims:
                        raise ModelConfigError(f"{key} NovelAI 尺寸格式无效")
                    if error := validate_novelai_pixel_size(*dims):
                        raise ModelConfigError(f"{key}: {error}")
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
            if provider.type == AdapterType.NOVELAI:
                # Expose the actual provider limit to router and preflight.
                limit = (
                    1
                    if provider.extra.get("reference_mode")
                    in {"img2img", "nai_img2img"}
                    else 16
                )
                if not data["max_refs"] or data["max_refs"] > limit:
                    data["max_refs"] = limit
                    sources["max_refs"] = "供应商默认"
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
                edit=refs != "none" and row.get("edit", True),
                text_to_image=row.get(
                    "text_to_image", caps.get("text_to_image", False)
                ),
                enabled=row.get("enabled", True),
                gif=row.get(
                    "gif",
                    provider.type == AdapterType.OPENAI
                    and (
                        provider.extra.get("auto_gif") is True
                        or provider.extra.get("output_format") == "gif"
                    ),
                ),
            )
            if provider.type == AdapterType.NOVELAI:
                data["gif"] = False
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
            if not provider.api_keys and provider.type not in (
                AdapterType.CODEX_OAUTH,
                AdapterType.COMFYUI,
                AdapterType.CUSTOM_HTTP,
            ):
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
    )

    def public(row):
        return {**{k: row[k] for k in fields}, "supports_pixels": row["native"]}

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


def select_size(profile, ratio, resolution, pixels=""):
    """Return the actual WxH override, or empty to keep adapter defaults."""
    sizes = profile["sizes"]
    if profile.get("_novelai") and profile["native"]:
        from ..shared.resolution import (
            parse_pixel_resolution,
            resolve_novelai_canvas,
            validate_novelai_pixel_size,
        )

        mode = profile["size_policy"]
        default = profile["default_size"] or (
            sizes[0] if sizes and mode == "fixed" else ""
        )
        if pixels:
            dims = parse_pixel_resolution(pixels)
            if not dims or validate_novelai_pixel_size(*dims):
                raise ModelConfigError(
                    "NovelAI 像素尺寸无效（64 的倍数且不超过画布限制）"
                )
            target = f"{dims[0]}x{dims[1]}"
        elif mode == "fixed" or (
            default
            and not any(v and v != UNSPECIFIED_OPTION for v in (ratio, resolution))
        ):
            target = default
        else:
            canvas, error = resolve_novelai_canvas(
                aspect_ratio=ratio, resolution=resolution
            )
            if error or canvas is None:
                raise ModelConfigError(error or "NovelAI 画幅无效")
            target = f"{canvas.width}x{canvas.height}"
        if mode == "fixed" and target != default:
            raise ModelConfigError("模型固定尺寸：" + default)
        if not sizes or target in sizes:
            return target
        if pixels or mode == "strict":
            raise ModelConfigError("模型仅支持尺寸：" + ", ".join(sizes))
        w, h = map(int, target.split("x"))
        return min(
            sizes,
            key=lambda s: (
                abs(math.log(int(s.split("x")[0]) * h / (int(s.split("x")[1]) * w))),
                abs(math.log(int(s.split("x")[0]) * int(s.split("x")[1]) / (w * h))),
            ),
        )
    if not profile["native"]:
        if pixels:
            raise ModelConfigError("此适配器不支持直接指定像素尺寸")
        return ""
    if not sizes and not pixels:
        return (
            profile["default_size"]
            if profile["size_policy"] == "fixed"
            or not any(v and v != UNSPECIFIED_OPTION for v in (ratio, resolution))
            else ""
        )
    default = profile["default_size"] or (
        sizes[0] if sizes and profile["size_policy"] == "fixed" else ""
    )
    mode = profile["size_policy"]
    if pixels:
        w, h = map(int, pixels.split("x"))
        if min(w, h) < 16 or max(w, h) > 16384 or w * h > 40000000:
            raise ModelConfigError("像素尺寸超出允许范围")
        if mode == "fixed" and pixels != default:
            raise ModelConfigError("模型固定尺寸：" + default)
        if not sizes or pixels in sizes:
            return pixels
        raise ModelConfigError("模型仅支持尺寸：" + ", ".join(sizes))
    if mode == "fixed" or (
        not any(v and v != UNSPECIFIED_OPTION for v in (ratio, resolution))
        and profile["native"]
    ):
        return default
    w, h = image_size(ratio, resolution)
    target = f"{w}x{h}"
    if target in sizes:
        return target
    if mode == "strict":
        raise ModelConfigError("模型仅支持尺寸：" + ", ".join(sizes))

    def distance(size):
        a, b = map(int, size.split("x"))
        return (abs(math.log(a * h / (b * w))), abs(math.log(a * b / (w * h))))

    return min(sizes, key=distance)


def incompatible(profile, count, gif, ratio, resolution, *, edit=False, pixels=""):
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
    if catalog.get(primary, {}).get("_novelai"):
        return
    seen = {primary}
    group = catalog[primary]["logical_id"].casefold() if primary in catalog else None
    if settings.enable_cross_channel_retry and group:
        for k in route_keys(catalog, group):
            if k not in seen and not catalog[k].get("_novelai"):
                seen.add(k)
                yield k, "cross_channel"
    if settings.enable_fallback_models:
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
                    k in seen
                    or catalog[k].get("_novelai")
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
