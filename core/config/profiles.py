"""Model metadata. Only allowlisted fields reach tools and service consumers."""

from __future__ import annotations

import re

from ..shared.constants import RESOLUTION_1K_MAP, RESOLUTION_2K_MAP, UNSPECIFIED_OPTION
from ..shared.types import AdapterType

AUTO = {"自动", "auto"}
LISTS = ("aliases", "shortcut_commands", "tags", "aspect_ratios", "resolutions")
SWITCHES = ("auto_select", "selectable", "enabled", "text_to_image", "edit", "gif")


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
        raise ValueError("模型 parameters 应为对象")
    for key, spec in specs.items():
        if not re.fullmatch(
            r"seed|negative_prompt|steps|cfg_scale|sampler|quality|output_format|extra_[a-z0-9_]+",
            key,
        ) or not isinstance(spec, dict):
            raise ValueError("非法模型扩展参数")
        kind = spec.get("type")
        value = spec.get("default")
        if type(value) not in {
            "int": (int,),
            "number": (int, float),
            "string": (str,),
            "bool": (bool,),
        }.get(kind, ()):
            raise ValueError(f"{key} 默认值类型错误")
        if "enum" in spec and (
            not isinstance(spec["enum"], list) or value not in spec["enum"]
        ):
            raise ValueError(f"{key} 不在允许的枚举中")
        if kind in ("int", "number") and not spec.get(
            "min", value
        ) <= value <= spec.get("max", value):
            raise ValueError(f"{key} 超出允许范围")
        result[key] = value
    return result


def model_row(provider, model):
    manual = provider.extra.get("model_profiles", {}).get(model, {})
    if not isinstance(manual, dict):
        raise ValueError("模型配置应为对象")
    remote = next(
        (
            item.get("capabilities", {})
            for item in provider.extra.get("model_cache", [])
            if item.get("id") == model
        ),
        {},
    )
    if (
        provider.extra.get("track_availability")
        and model in provider.extra.get("discovered_ids", [])
        and not any(
            item.get("id") == model for item in provider.extra.get("model_cache", [])
        )
    ):
        remote = {"enabled": False}
    return {**remote, **manual}


def profiles(providers):
    result = {}
    used = {
        "aliases": set(AUTO),
        "shortcut_commands": set(AUTO)
        | {"生图", "生图任务", "生图模型", "生图取消", "预设"},
    }
    for provider in providers:
        rows = provider.extra.get("model_profiles", {})
        if not isinstance(rows, dict):
            raise ValueError("model_profiles 应为按模型 ID 索引的对象")
        for model in provider.available_models:
            key = f"{provider.name}/{model}" if provider.name else model
            row = model_row(provider, model)
            if not isinstance(row, dict):
                raise ValueError(f"{key} 模型配置应为对象")
            data = {"parameters": list(extension_defaults(row))}
            sizes = row.get("sizes", [])
            if not isinstance(sizes, list) or not all(
                isinstance(s, str) and re.fullmatch(r"[1-9]\d{0,4}[×x][1-9]\d{0,4}", s)
                for s in sizes
            ):
                raise ValueError(f"{key} 原生尺寸应为 1024x1024 等格式")
            data["sizes"] = [s.replace("×", "x") for s in sizes]
            for field in LISTS:
                values = row.get(field, [])
                if not isinstance(values, list) or not all(
                    isinstance(v, str) and v.strip() for v in values
                ):
                    raise ValueError(f"{key} {field} 应为非空字符串列表")
                data[field] = [v.strip() for v in values]
                if field in used:
                    for v in data[field]:
                        if (
                            not re.fullmatch(r"[\w.-]{1,64}", v)
                            or v.casefold() in used[field]
                        ):
                            raise ValueError(
                                f"{key} 别名或快捷指令非法、保留或重复: {v}"
                            )
                        used[field].add(v.casefold())
            for field in ("display_name", "description"):
                if not isinstance(row.get(field, ""), str):
                    raise ValueError(f"{key} {field} 应为文本")
                data[field] = row.get(field, "")[:500]
            for field in ("min_refs", "max_refs", "priority"):
                value = row.get(field, 0)
                if type(value) is not int or value < 0:
                    raise ValueError(f"{key} {field} 应为非负整数")
                data[field] = value
            for field in SWITCHES:
                if field in row and type(row[field]) is not bool:
                    raise ValueError(f"{key} {field} 应为布尔值")
            caps = provider.capability_options
            refs = row.get(
                "references", "optional" if caps.get("image_to_image") else "none"
            )
            if refs not in ("none", "optional", "required"):
                raise ValueError(f"{key} 参考图模式无效")
            if refs == "required":
                data["min_refs"] = max(1, data["min_refs"])
            if (data["max_refs"] and data["max_refs"] < data["min_refs"]) or (
                refs == "none" and (data["min_refs"] or row.get("edit"))
            ):
                raise ValueError(f"{key} 参考图限制冲突")
            data.update(
                references=refs,
                supports_ratio=bool(data["aspect_ratios"] or caps.get("aspect_ratio")),
                supports_resolution=bool(data["resolutions"] or caps.get("resolution")),
                edit=row.get("edit", refs != "none"),
                text_to_image=row.get(
                    "text_to_image", caps.get("text_to_image", False)
                ),
                auto_select=row.get("auto_select", False),
                enabled=row.get("enabled", True),
                selectable=row.get("selectable", True),
                gif=row.get(
                    "gif",
                    provider.type == AdapterType.OPENAI
                    and (
                        provider.extra.get("auto_gif") is True
                        or provider.extra.get("output_format") == "gif"
                    ),
                ),
            )
            result[key] = data
    return result


def resolve_choice(catalog, choice):
    if choice in catalog:
        return choice
    hits = [
        key
        for key, p in catalog.items()
        if choice.casefold() in map(str.casefold, p["aliases"])
    ]
    if len(hits) > 1:
        raise ValueError("模型别名冲突，请管理员修改")
    return hits[0] if hits else choice


def incompatible(profile, count, gif, ratio, resolution, *, edit=False):
    if not profile["enabled"]:
        return "模型已停用"
    if edit and (not count or not profile["edit"]):
        return "编辑需要参考图和支持编辑的模型"
    if count and profile["references"] == "none":
        return "模型不接受参考图"
    if count < profile["min_refs"] or (
        profile["max_refs"] and count > profile["max_refs"]
    ):
        return "参考图数量不满足模型限制"
    if not count and not profile["text_to_image"]:
        return "模型不支持文生图"
    if gif and not profile["gif"]:
        return "模型不支持 GIF"
    if profile["sizes"]:
        try:
            w, h = image_size(ratio, resolution)
        except (ValueError, ZeroDivisionError):
            return "尺寸格式无效"
        if f"{w}x{h}" not in profile["sizes"]:
            return "模型仅支持尺寸：" + ", ".join(profile["sizes"])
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


def rank_models(
    catalog,
    prompt,
    current,
    count,
    gif,
    ratio,
    resolution,
    *,
    prefer_session=False,
    edit=False,
):
    def score(key):
        p = catalog[key]
        matches = sum(
            tag.casefold() in prompt.casefold() for tag in p["tags"] + p["aliases"]
        )
        return matches, p["priority"], prefer_session and key == current

    return sorted(
        (
            key
            for key, p in catalog.items()
            if p["auto_select"]
            and p["selectable"]
            and not incompatible(p, count, gif, ratio, resolution, edit=edit)
        ),
        key=score,
        reverse=True,
    )
