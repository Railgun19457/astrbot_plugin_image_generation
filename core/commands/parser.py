"""Parse only one leading block. Shortcut defaults are structured, never command text."""

import json
import re
import shlex
from dataclasses import dataclass, field

from ..shared.constants import SUPPORTED_ASPECT_RATIOS, SUPPORTED_RESOLUTIONS

KINDS = {"模型": "model", "预设": "preset", "人设": "persona"}
SIZE = re.compile(r"(\d+)[*xX×](\d+)")


@dataclass(frozen=True, kw_only=True)
class ParsedCommand:
    prompt: str = ""
    model: str = ""
    edit: bool = False
    gif: bool = False
    negative_prompt: str | None = None
    parameters: dict = field(default_factory=dict)
    count: int | None = None
    pixels: str = ""
    ratio: str = ""
    resolution: str = ""
    presets: tuple[str, ...] = ()
    personas: tuple[str, ...] = ()


def name_index(catalog, presets, personas, routes=None):
    index = {}

    def add(kind, name, key):
        if name:
            index.setdefault(name.casefold(), {}).setdefault(kind, {}).setdefault(
                key, None
            )

    logical_names = {}
    for key, row in catalog.items():
        model = row.get("logical_id") or key.split("/", 1)[-1]
        model = logical_names.setdefault(model.casefold(), model)
        for alias in [model, row.get("display_name"), *row["aliases"]]:
            add("模型", alias, model)
    for key in catalog:
        if "/" in key:
            index[key.casefold()] = {
                "模型": {key: None},
                **{
                    k: v
                    for k, v in index.get(key.casefold(), {}).items()
                    if k != "模型"
                },
            }
    for id, route in (routes or {}).items():
        for alias in ("@route/" + id, id, route.get("display_name")):
            add("模型", alias, "@route/" + id)
    for kind, entries in (("预设", presets), ("人设", personas)):
        for name in entries:
            add(kind, name, name)
    return index


def resolve(index, value, kind="", retry=None):
    matches = index.get(value.casefold(), {})
    if kind:
        matches = {kind: matches[kind]} if kind in matches else {}
    if not matches:
        raise ValueError(f"未知{kind or '参数'}「{value}」")
    if len(matches) > 1:
        examples = " 或 ".join(retry(k) for k in matches)
        raise ValueError(f"「{value}」同时匹配{'、'.join(matches)}，请重试 {examples}")
    kind, values = next(iter(matches.items()))
    if len(values) > 1:
        raise ValueError(f"{kind}「{value}」有多个匹配，请使用供应商/模型或唯一别名")
    return KINDS[kind], next(iter(values))


def normalize_size(value):
    match = SIZE.fullmatch(value)
    if not match or any(len(v) > 5 or int(v) < 1 for v in match.groups()):
        raise ValueError("尺寸宽高须为正整数，例如 1216x832")
    return f"{int(match[1])}x{int(match[2])}"


def checked(data):
    if data.get("pixels") and (data.get("ratio") or data.get("resolution")):
        raise ValueError("像素尺寸不能与比例或分辨率同时指定")
    if data.get("ratio") and data["ratio"] not in SUPPORTED_ASPECT_RATIOS:
        raise ValueError("不支持的宽高比")
    if data.get("resolution") and data["resolution"] not in SUPPORTED_RESOLUTIONS:
        raise ValueError("不支持的分辨率")
    if "count" in data and (
        type(data["count"]) is not int or not 0 < data["count"] <= 999999999
    ):
        raise ValueError("数量需为正整数")
    return ParsedCommand(**data)


def defaults(raw, index):
    if (
        not isinstance(raw, dict)
        or raw.keys() - ParsedCommand.__dataclass_fields__.keys()
    ):
        raise ValueError("快捷指令生图参数无效")
    data = {k: v for k, v in raw.items() if v not in (None, "", [])}
    if raw.get("negative_prompt") == "":
        data["negative_prompt"] = ""
    for key, value in list(data.items()):
        if key in ("presets", "personas"):
            if not isinstance(value, list) or not all(
                isinstance(v, str) for v in value
            ):
                raise ValueError("预设和人设须为名称列表")
            kind = "预设" if key == "presets" else "人设"
            data[key] = tuple(dict.fromkeys(resolve(index, v, kind)[1] for v in value))
        elif key == "parameters":
            if not isinstance(value, dict):
                raise ValueError("高级参数应为对象")
        elif key in ("edit", "gif"):
            if not isinstance(value, bool):
                raise ValueError("编辑和 GIF 参数须为开关")
        elif key != "count" and not isinstance(value, str):
            raise ValueError("快捷指令参数须为文本")
    if "model" in data and data["model"].casefold() not in ("自动", "auto"):
        data["model"] = resolve(index, data["model"], "模型")[1]
    if "pixels" in data:
        data["pixels"] = normalize_size(data["pixels"])
    return checked(data)


def parse_command(text, index, shortcut=None):
    head, *tail = text.strip().split(maxsplit=1)
    body = tail[0] if tail else ""
    tokens = []
    if body.startswith(("[", "【")):
        end = "]" if body[0] == "[" else "】"
        quote = ""
        escaped = False
        for pos, char in enumerate(body[1:], 1):
            if escaped:
                escaped = False
            elif char == "\\" and quote != "'":
                escaped = True
            elif quote:
                if char == quote:
                    quote = ""
            elif char in ("'", '"'):
                quote = char
            elif char == end:
                break
        else:
            raise ValueError("参数块或引号未闭合")
        tokens = shlex.split(body[1:pos])
        body = body[pos + 1 :].lstrip()
    fields = {}
    for i, token in enumerate(tokens):
        value = token.replace("：", ":", 1)
        prefix, sep, name = value.partition(":")
        if token.startswith(("负面=", "negative_prompt=")):
            key, value = "negative_prompt", token.split("=", 1)[1]
        elif "=" in token:
            param, raw = token.split("=", 1)
            if not re.fullmatch(r"[a-z][a-z0-9_]*", param):
                raise ValueError("高级参数名称无效")
            params = fields.setdefault("parameters", {})
            if param in params:
                raise ValueError(f"参数重复：{param}")
            try:
                params[param] = json.loads(raw)
            except json.JSONDecodeError:
                params[param] = raw
            continue
        elif sep and prefix in KINDS:
            key, value = resolve(index, name, prefix)
        elif value.isdecimal():
            if len(value) > 9:
                raise ValueError("数量过大")
            key, value = "count", int(value)
        elif re.fullmatch(r"\d+:\d+", value):
            key = "ratio"
        elif re.fullmatch(r"\d+(?:\.\d+)?[kK]", value):
            key, value = "resolution", value.upper()
        elif SIZE.fullmatch(value):
            key, value = "pixels", normalize_size(value)
        elif value.casefold() in ("gif", "编辑"):
            key, value = ("edit" if value == "编辑" else "gif"), True
        elif value.casefold() in ("自动", "auto"):
            key = "model"
        else:

            def retry(kind, i=i, token=token):
                args = tokens.copy()
                args[i] = kind + ":" + token
                return f"/{head.lstrip('/')} [{shlex.join(args)}] {body}".rstrip()

            key, value = resolve(index, token, retry=retry)
        if key in ("preset", "persona"):
            group = key + "s"
            fields[group] = tuple(dict.fromkeys((*fields.get(group, ()), value)))
        elif key in fields:
            raise ValueError(f"参数重复「{token}」")
        else:
            fields[key] = value
    data = vars(shortcut).copy() if shortcut else {}
    if fields.keys() & {"ratio", "resolution", "pixels"}:
        for k in ("ratio", "resolution", "pixels"):
            data.pop(k, None)
    if "parameters" in fields:
        fields["parameters"] = {**data.get("parameters", {}), **fields["parameters"]}
    data.update(fields)
    if data.get("count") is None:
        data.pop("count", None)
    data["prompt"] = "\n".join(filter(None, (data.get("prompt"), body)))
    return checked(data)
