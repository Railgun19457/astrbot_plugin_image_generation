"""Command grammar. Never tokenize the literal prompt."""

import re
from dataclasses import dataclass

from ..generation.options import (
    GenerationOptions,
    parse_generation_options,
    split_gif_prompt_option,
    split_trailing_count_token,
)
from ..model_command import split_choice, split_pixels
from ..shared.constants import SUPPORTED_ASPECT_RATIOS, SUPPORTED_RESOLUTIONS


@dataclass(frozen=True)
class ParsedCommand:
    choice: str
    edit: bool
    count: int | None
    pixels: str
    options: GenerationOptions
    templates: tuple[tuple[str, str], ...]
    literal: bool


def parse_command(text, shortcut=""):
    head, *tail = text.strip().split(maxsplit=1)
    choice, _ = split_choice(head, shortcut)
    body = tail[0] if tail else ""
    flags = {}
    templates = []
    literal = False
    while body.startswith("--"):
        token, *tail = body.split(maxsplit=1)
        body = tail[0] if tail else ""
        if token == "--":
            literal = True
            break
        key = token[2:]
        if key in ("edit", "gif"):
            flags[key] = True
            continue
        if key not in (
            "model",
            "ratio",
            "resolution",
            "count",
            "size",
            "preset",
            "persona",
        ):
            raise ValueError(f"未知选项 {token}，如需保留原文请在正文前加 --")
        match = re.match(r"""(?:"([^"]+)"|'([^']+)'|([^'"\s]\S*))(?=\s|$)""", body)
        if not match or body.startswith("--"):
            raise ValueError(f"{token} 缺少参数或引号未闭合")
        value = next(x for x in match.groups() if x).strip()
        if not value:
            raise ValueError(f"{token} 缺少参数")
        body = body[match.end() :].lstrip()
        if key in ("preset", "persona"):
            templates.append((key, value))
        elif key in flags or (key == "model" and choice):
            raise ValueError(f"请只指定一次 {token}")
        else:
            flags[key] = value
    pixels = ""
    count = None
    gif = False
    if literal:
        opts = GenerationOptions(body)
    else:
        body, gif = split_gif_prompt_option(body)
        body, count = split_trailing_count_token(body)
        body, pixels = split_pixels(body)
        if pixels and count is None:
            body, count = split_trailing_count_token(body)
        opts = parse_generation_options(body)
        if opts.error:
            raise ValueError(opts.error)
    for key, old in (
        ("count", count),
        ("ratio", opts.aspect_ratio),
        ("resolution", opts.resolution),
        ("size", pixels),
    ):
        if old and key in flags:
            raise ValueError(f"请勿重复指定 --{key}")
    ratio = flags.get("ratio", opts.aspect_ratio)
    resolution = flags.get("resolution", opts.resolution)
    if ratio:
        ratio = ratio.replace("：", ":")
        if ratio not in SUPPORTED_ASPECT_RATIOS:
            raise ValueError("不支持的宽高比")
    if resolution:
        resolution = resolution.upper()
        if resolution not in SUPPORTED_RESOLUTIONS:
            raise ValueError("不支持的分辨率")
    if "size" in flags:
        rest, pixels = split_pixels(flags["size"])
        if rest or not pixels or min(map(int, pixels.split("x"))) <= 0:
            raise ValueError("请使用 --size 1216x832")
    if pixels and (ratio or resolution):
        raise ValueError("像素尺寸不能与比例或分辨率同时指定")
    count = flags.get("count", count)
    if count and (not count.isdecimal() or len(count) > 9 or int(count) < 1):
        raise ValueError("数量需为正整数")
    return ParsedCommand(
        flags.get("model", choice),
        "edit" in flags,
        int(count) if count else None,
        pixels,
        GenerationOptions(
            opts.prompt,
            ratio,
            resolution,
            None,
            gif or opts.gif_requested or "gif" in flags,
        ),
        tuple(templates),
        literal,
    )
