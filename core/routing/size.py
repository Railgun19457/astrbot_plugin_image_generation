"""Resolve dimensions for validation, preview and execution without any HTTP client."""

import math
import re
from dataclasses import dataclass

from ..shared.constants import RESOLUTION_1K_MAP, RESOLUTION_2K_MAP, UNSPECIFIED_OPTION

SIZE = re.compile(r"(\d+)[*xX×](\d+)")


def is_explicit_size(value):
    return str(value or "").strip() not in ("", UNSPECIFIED_OPTION)


def normalize_size(value, ratio=None, resolution=None):
    if is_explicit_size(ratio) or is_explicit_size(resolution):
        raise ValueError("像素尺寸不能与比例或分辨率同时指定")
    match = SIZE.fullmatch(str(value))
    if not match or any(len(v) > 5 or int(v) < 1 for v in match.groups()):
        raise ValueError("尺寸宽高须为正整数，例如 1216x832")
    return f"{int(match[1])}x{int(match[2])}"


@dataclass(frozen=True)
class SizeRequest:
    ratio: str | None
    resolution: str | None
    pixels: str = ""


@dataclass(frozen=True)
class ResolvedSize:
    width: int
    height: int

    def __str__(self):
        return f"{self.width}x{self.height}"


def image_size(ratio, resolution):
    ratio = ratio if ratio and ratio != UNSPECIFIED_OPTION else "1:1"
    table = RESOLUTION_2K_MAP if resolution == "2K" else RESOLUTION_1K_MAP
    if ratio in table:
        width, height = map(int, table[ratio].split("x"))
    else:
        a, b = map(int, ratio.split(":"))
        if min(a, b) <= 0:
            raise ValueError("比例应为正数")
        edge = 2048 if resolution == "2K" else 1024
        width, height = (max(1, round(edge * i / max(a, b))) for i in (a, b))
    scale = {"4K": 4, "1.5K": 1.5}.get(resolution, 1)
    return int(width * scale), int(height * scale)


def select_size(profile, ratio, resolution, pixels=""):
    size = resolve_size(profile, SizeRequest(ratio, resolution, pixels))
    return str(size) if size else ""


def resolve_size(profile, intent: SizeRequest) -> ResolvedSize | None:
    ratio, resolution, pixels = intent.ratio, intent.resolution, intent.pixels
    size = _select_size(profile, ratio, resolution, pixels)
    definition = profile.get("_definition")
    if definition:
        if not size and definition.resolve_size:
            size = definition.resolve_size(ratio, resolution)
        if size:
            definition.sizes.check(*map(int, size.split("x")))
    return ResolvedSize(*map(int, size.split("x"))) if size else None


def _select_size(profile, ratio, resolution, pixels=""):
    """Return the actual WxH override, or empty to keep adapter defaults."""
    sizes = profile["sizes"]
    if not profile["native"]:
        if pixels:
            raise ValueError("此适配器不支持直接指定像素尺寸")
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
            raise ValueError("像素尺寸超出允许范围")
        if mode == "fixed" and pixels != default:
            raise ValueError("模型固定尺寸：" + default)
        if not sizes or pixels in sizes:
            return pixels
        raise ValueError("模型仅支持尺寸：" + ", ".join(sizes))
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
        raise ValueError("模型仅支持尺寸：" + ", ".join(sizes))

    def distance(size):
        a, b = map(int, size.split("x"))
        return (abs(math.log(a * h / (b * w))), abs(math.log(a * b / (w * h))))

    return min(sizes, key=distance)
