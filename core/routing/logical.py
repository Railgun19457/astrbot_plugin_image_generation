"""Common model settings keyed by logical ID."""

SHARED_FIELDS = frozenset(
    {
        "display_name",
        "aliases",
        "references",
        "min_refs",
        "max_refs",
        "text_to_image",
        "edit",
        "gif",
        "negative_prompt",
        "parameters",
        "aspect_ratios",
        "resolutions",
        "sizes",
        "default_size",
        "supports_ratio",
        "supports_resolution",
        "supports_pixels",
    }
)


def model_defaults(models):
    if not isinstance(models, dict):
        raise ValueError("逻辑模型应为对象")
    result = {}
    for name, values in models.items():
        if (
            not isinstance(name, str)
            or not name.strip()
            or name.strip() != name
            or name.casefold() in result
        ):
            raise ValueError("逻辑模型 ID 无效或重复")
        if not isinstance(values, dict) or values.keys() - SHARED_FIELDS:
            raise ValueError(f"{name} 的逻辑模型属性无效")
        if not isinstance(values.get("parameters", {}), dict):
            raise ValueError(f"{name} 的参数应为对象")
        result[name.casefold()] = values
    return result
