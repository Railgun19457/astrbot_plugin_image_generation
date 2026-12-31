"""Resolve each channel independently, retaining explicit empty values."""

import re

from ..schema.compiler import validate_value, visible


def parameters_for(definition, provider, row, traits):
    specs = dict(definition.schema.get("parameters", {}))
    negative = "negative_prompt" in definition.schema["items"]
    if traits.get("dynamic"):
        for key, field in row.get("parameters", {}).items():
            if not re.fullmatch(
                r"seed|negative_prompt|steps|cfg_scale|sampler|scheduler|strength|quality|output_format|background|extra_[a-z0-9_]+",
                key,
            ):
                raise ValueError(f"不允许的扩展参数 {key}")
            if (
                not isinstance(field, dict)
                or field.keys()
                - {
                    "type",
                    "default",
                    "min",
                    "max",
                    "step",
                    "enum",
                    "options",
                    "allow_override",
                    "description",
                    "hint",
                }
                or "default" not in field
            ):
                raise ValueError(f"{key} 声明无效")
            if key == "negative_prompt":
                if field.get("type") != "string" or not isinstance(
                    field["default"], str
                ):
                    raise ValueError("负面提示词必须是文本")
                negative = True
                continue
            spec = dict(
                field,
                allow_override=field.get("allow_override", True),
                expose_to_llm=False,
            )
            if spec.get("type") == "number":
                spec["type"] = "float"
            if "enum" in field:
                spec["options"] = field["enum"]
            if spec.get("type") not in ("int", "float", "string", "bool"):
                raise ValueError(f"{key} 类型无效")
            validate_value(key, spec, spec["default"])
            specs[key] = spec
    defaults = {k: v["default"] for k, v in specs.items() if "default" in v}
    if negative and "negative_prompt" in row.get("parameters", {}):
        defaults["negative_prompt"] = row["parameters"]["negative_prompt"]["default"]
    defaults.update(provider.extra.get("defaults", {}))
    defaults.update(row.get("values", {}))
    if row.get("negative_prompt") is True and not negative:
        raise ValueError("当前协议不支持负面提示词")
    negative = negative and row.get("negative_prompt", True)
    profile = {
        "negative_prompt": negative,
        "parameter_schema": specs,
        "parameters": list(specs),
        "_defaults": {},
        "_negative": None,
    }
    text = defaults.pop("negative_prompt", None)
    profile["_negative"], profile["_defaults"] = resolve_parameters(
        profile, text if negative else None, defaults, initial=True
    )
    return profile


def resolve_parameters(profile, negative, values, *, initial=False, llm=False):
    if negative is not None and not isinstance(negative, str):
        raise ValueError("负面提示词必须是文本")
    if negative and not profile.get("negative_prompt"):
        raise ValueError("模型不支持负面提示词")
    if not isinstance(values, dict):
        raise ValueError("parameters 必须是对象")
    merged = dict(profile.get("_defaults", {}))
    for key, value in values.items():
        spec = profile.get("parameter_schema", {}).get(key)
        if (
            not spec
            or (not initial and not spec.get("allow_override"))
            or (llm and not spec.get("expose_to_llm"))
        ):
            raise ValueError(f"模型不允许此参数：{key}")
        validate_value(f"parameters.{key}", spec, value)
        merged[key] = value
    active = {
        key: value
        for key, value in merged.items()
        if visible(profile["parameter_schema"][key], merged)
    }
    if not initial and values.keys() - active.keys():
        raise ValueError("参数条件未满足")
    return (profile.get("_negative") if negative is None else negative), active
