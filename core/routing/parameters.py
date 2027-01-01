"""Resolve each channel independently, retaining explicit empty values."""

from ..schema.compiler import compile_parameters, validate_value, visible


def parameters_for(definition, provider, row):
    specs = dict(definition.schema.get("parameters", {}))
    negative = "negative_prompt" in definition.schema["items"]
    if definition.dynamic_parameters:
        if not isinstance(row.get("specs", {}), dict):
            raise ValueError("扩展参数定义必须是 JSON 对象")
        dynamic = {}
        for key, field in row.get("specs", {}).items():
            if (
                not isinstance(field, dict)
                or "default" not in field
                or field.keys()
                - {
                    "type",
                    "default",
                    "min",
                    "max",
                    "step",
                    "options",
                    "allow_override",
                    "description",
                    "hint",
                }
            ):
                raise ValueError(f"{key} 声明无效")
            spec = {"allow_override": True, **field}
            if "options" in spec and (
                not isinstance(spec["options"], list)
                or any(isinstance(item, (dict, list)) for item in spec["options"])
            ):
                raise ValueError(f"{key} 枚举必须为简单值列表")
            if spec.get("type") not in ("int", "float", "string", "bool"):
                raise ValueError(f"{key} 类型无效")
            if key == "negative_prompt":
                if spec["type"] != "string":
                    raise ValueError("负面提示词必须是文本")
                validate_value(key, spec, spec["default"])
                negative = True
                continue
            dynamic[key] = spec
        compile_parameters("specs", dynamic)
        specs.update(dynamic)
    defaults = {k: v["default"] for k, v in specs.items() if "default" in v}
    if negative and "negative_prompt" in row.get("specs", {}):
        defaults["negative_prompt"] = row["specs"]["negative_prompt"]["default"]
    defaults.update(provider.defaults)
    defaults.update(row.get("parameters", {}))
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


def resolve_parameters(
    profile, negative, values, *, initial=False, llm=False, snapshot=False
):
    if negative is not None and not isinstance(negative, str):
        raise ValueError("负面提示词必须是文本")
    if negative and not profile.get("negative_prompt"):
        raise ValueError("模型不支持负面提示词")
    if not isinstance(values, dict):
        raise ValueError("parameters 必须是对象")
    merged = {} if snapshot else dict(profile.get("_defaults", {}))
    for key, value in values.items():
        spec = profile.get("parameter_schema", {}).get(key)
        if (
            not spec
            or (not (initial or snapshot) and not spec.get("allow_override"))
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
    return (
        profile.get("_negative") if negative is None and not snapshot else negative
    ), active
