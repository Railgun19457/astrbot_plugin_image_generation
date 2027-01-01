"""Expand common fields and check provider metadata before exposing it."""

import json
import math
import re
from decimal import Decimal, InvalidOperation
from graphlib import TopologicalSorter
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

COMMON = json.loads(Path(__file__).with_name("common.json").read_text(encoding="utf-8"))
TYPES = {
    "string": (str,),
    "text": (str,),
    "int": (int,),
    "float": (int, float),
    "bool": (bool,),
    "list": (list,),
    "file": (list,),
    "object": (dict,),
    "template_list": (list,),
    "json": (dict, list, int, float, str, bool, type(None)),
}


def visible(meta: dict, values: dict) -> bool:
    return all(values.get(k) == v for k, v in meta.get("condition", {}).items())


def active_values(fields, raw):
    """Resolve defaults and recursively drop hidden fields without mutating drafts."""
    values = {k: f["default"] for k, f in fields.items() if "default" in f} | raw
    result = {}
    for key, meta in fields.items():
        if key not in values or not visible(meta, values):
            continue
        value = values[key]
        if meta["type"] == "object":
            value = active_values(meta["items"], value)
        elif meta["type"] == "template_list":
            value = [
                dict(
                    active_values(meta["templates"][item["type"]]["items"], item),
                    type=item["type"],
                )
                for item in value
            ]
        result[key] = value
    return result


def validate_value(path: str, meta: dict, value: Any) -> None:
    kind = meta["type"]
    if type(value) not in TYPES[kind]:
        raise ValueError(f"{path}: expected {kind}")
    if kind in {"float", "int"}:
        limits = meta.get("slider", {}) | meta
        if (isinstance(value, float) and not math.isfinite(value)) or not limits.get(
            "min", -math.inf
        ) <= value <= limits.get("max", math.inf):
            raise ValueError(f"{path}: out of range")
        if "step" in limits:
            step = Decimal(str(limits["step"]))
            offset = Decimal(str(value)) - Decimal(str(limits.get("min", 0)))
            try:
                if step <= 0 or offset % step:
                    raise ValueError(f"{path}: invalid step")
            except InvalidOperation as exc:
                raise ValueError(f"{path}: invalid step") from exc
    if kind == "json":
        json.dumps(value, allow_nan=False)
    if kind in ("string", "text"):
        if (
            not meta.get("min_length", 0)
            <= len(value)
            <= meta.get("max_length", math.inf)
        ):
            raise ValueError(f"{path}: 长度超限")
        if value and meta.get("pattern") and not re.fullmatch(meta["pattern"], value):
            raise ValueError(f"{path}: 格式错误")
        if value and meta.get("format") == "url":
            url = urlsplit(value)
            if not url.hostname or url.scheme not in {"http", "https"}:
                raise ValueError(f"{path}: URL 无效")
        if value and (
            meta.get("editor_language") == "json" or meta.get("format") == "json"
        ):
            try:
                json.loads(value)
            except ValueError as exc:
                raise ValueError(f"{path}: JSON 格式错误") from exc
    if kind == "object":
        validate_object(path, meta["items"], value)
    if kind in ("list", "template_list", "file"):
        if (
            not meta.get("min_items", 0)
            <= len(value)
            <= meta.get("max_items", math.inf)
        ):
            raise ValueError(f"{path}: 数量超限")
        for i, item in enumerate(value):
            label = f"{path}[{i}]"
            if kind == "template_list":
                spec = (
                    meta["templates"].get(item.get("type"))
                    if isinstance(item, dict)
                    else None
                )
                if not spec:
                    raise ValueError(f"{label}: 模板无效")
                validate_object(
                    label, spec["items"], {k: v for k, v in item.items() if k != "type"}
                )
            elif kind == "file":
                if (
                    not isinstance(item, str)
                    or not item
                    or (
                        meta.get("file_types")
                        and Path(item).suffix.lower().lstrip(".")
                        not in meta["file_types"]
                    )
                ):
                    raise ValueError(f"{label}: 文件引用无效")
            else:
                validate_value(
                    label,
                    meta.get("items", {"type": meta.get("items_type", "string")}),
                    item,
                )
    if "options" in meta:
        values = value if kind == "list" else [value]
        if any(item not in meta["options"] for item in values):
            raise ValueError(f"{path}: invalid option")


def validate_object(path, fields, values):
    unknown = values.keys() - fields.keys()
    if unknown:
        raise ValueError(f"{path}: 未声明字段 {sorted(unknown)}")
    effective = {k: f.get("default") for k, f in fields.items()} | values
    for key, field in fields.items():
        if key in values:
            validate_value(f"{path}.{key}", field, values[key])
        if (
            field.get("required")
            and visible(field, effective)
            and effective[key] in (None, "", [])
        ):
            raise ValueError(f"{path}.{key}: 必填")


def compile_fields(prefix, fields):
    graph = TopologicalSorter()
    for key, field in fields.items():
        label = f"{prefix}.{key}"
        if "use" in field:
            ref = field.pop("use")
            if ref not in COMMON:
                raise ValueError(f"{label}: unknown reference {ref}")
            fields[key] = field = COMMON[ref] | field
        if field.get("type") not in TYPES:
            raise ValueError(f"{label}: unknown field type")
        if field.get("component") not in (None, "controller_model"):
            raise ValueError(f"{label}: unknown component")
        if key in {"__proto__", "constructor", "prototype"}:
            raise ValueError(f"{label}: 保留字段")
        for attr, val in field.get("slider", {}).items():
            if attr in field and field[attr] != val:
                raise ValueError(f"{label}: {attr} 约束冲突")
            field[attr] = val
        for attr in ("min", "max", "step"):
            if attr in field:
                number = field[attr]
                if type(number) not in (int, float) or (
                    type(number) is float and not math.isfinite(number)
                ):
                    raise ValueError(f"{label}: {attr} 必须为有限数值")
        if (
            field.get("min", -math.inf) > field.get("max", math.inf)
            or field.get("step", 1) <= 0
        ):
            raise ValueError(f"{label}: 无效范围")
        if "options" in field and not isinstance(field["options"], list):
            raise ValueError(f"{label}: options 必须为列表")
        if "options" in field and any(isinstance(o, dict) for o in field["options"]):
            opts = field["options"]
            field["labels"] = [
                o["label"] if isinstance(o, dict) else str(o) for o in opts
            ]
            field["options"] = [o["value"] if isinstance(o, dict) else o for o in opts]
        if field.get("pattern"):
            re.compile(field["pattern"])
        if field["type"] == "object":
            compile_fields(label, field["items"])
        if field["type"] == "template_list":
            for name, template in field["templates"].items():
                compile_fields(f"{label}.{name}", template["items"])
        if field["type"] == "list" and "items" in field:
            compile_fields(label, {"item": field["items"]})
        if field.get("action") is not None:
            raise ValueError(f"{label}: 未注册操作")
        if field.get("secret") and field.get("default"):
            raise ValueError(f"{label}: 敏感字段不允许非空默认值")
        dependencies = field.get("condition", {})
        if dependencies.keys() - fields.keys():
            raise ValueError(f"{label}: unknown condition field")
        graph.add(key, *dependencies)
        if "default" in field:
            validate_value(label, field, field["default"])
    graph.prepare()
    for key, field in fields.items():
        for dependency, expected in field.get("condition", {}).items():
            validate_value(
                f"{prefix}.{key}.condition.{dependency}",
                fields[dependency],
                expected,
            )


PARAMETER_NAMES = {
    "seed",
    "steps",
    "cfg_scale",
    "sampler",
    "scheduler",
    "strength",
    "quality",
    "output_format",
    "background",
}


def compile_parameters(prefix, specs, *, namespace=None):
    """Use the same field rules for static schemas and Custom HTTP model specs."""
    compile_fields(prefix, specs)
    extra = "extra_" + (namespace + "_" if namespace else "")
    for key, spec in specs.items():
        if (
            spec.get("secret")
            or spec["type"] in {"file", "object", "template_list", "json"}
            or (
                key not in PARAMETER_NAMES
                and not re.fullmatch(re.escape(extra) + r"[a-z0-9_]+", key)
            )
        ):
            raise ValueError(f"{prefix}: 非法生成参数 {key}")
        for flag in ("expose_to_llm", "allow_override"):
            if flag in spec and type(spec[flag]) is not bool:
                raise ValueError(f"{prefix}.{key}.{flag} 应为开关")


def compile_schema(path: Path) -> dict[str, Any]:
    schema = json.loads(path.read_text(encoding="utf-8"))
    fields = schema.pop("fields")
    compile_fields(path.parent.name, fields)
    for key, meta in fields.items():
        if meta.get("scope", "adapter") not in {
            "provider",
            "connection",
            "adapter",
            "defaults",
        } or meta.get("placement", "advanced") not in {
            "basic",
            "network",
            "special",
            "advanced",
        }:
            raise ValueError(f"{path}: {key} 字段归属或分组无效")
    parameters = schema.get("parameters", {})
    if parameters.keys() & fields.keys():
        raise ValueError(f"{path}: 配置与请求参数重名")
    compile_parameters(
        path.parent.name + ".parameters", parameters, namespace=path.parent.name
    )
    seen = set()
    grouped = set()
    for section in schema.get("sections", []):
        name = section["id"]
        if not name or name in seen or not section.get("title"):
            raise ValueError(f"{path}: invalid section {name}")
        seen.add(name)
        for key in section["fields"]:
            if key not in fields or key in grouped:
                raise ValueError(f"{path}: invalid section field {name}.{key}")
            grouped.add(key)
    return {**schema, "items": fields}
