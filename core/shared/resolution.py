"""Pixel resolution validation helpers for NovelAI."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from .constants import (
    SUPPORTED_ASPECT_RATIOS,
    SUPPORTED_RESOLUTIONS,
    UNSPECIFIED_OPTION,
)
from .types import AdapterType

NOVELAI_MAX_PIXELS = 1_048_576
NOVELAI_MAX_STEPS = 28
NOVELAI_MIN_SIDE = 64
NOVELAI_MAX_SIDE = 1600
NOVELAI_SIDE_MULTIPLE = 64
NOVELAI_GENERIC_TIERS = frozenset({"1K", "1.5K", "2K", "4K"})
NOVELAI_DEFAULT_SIZE = (832, 1216)
NOVELAI_ASPECT_TOLERANCE = 0.10

# Preferred NAI canvases for each user-facing ratio.  These are verified legal
# sizes (64-pixel grid, side <=1600, pixels <=1048576).  A few entries are
# intentionally close rather than mathematically exact; the returned
# ``target_canvas.aspect_ratio`` always reports the reduced *actual* pixel
# ratio, never the requested approximation label.
NOVELAI_ASPECT_CANVASES: dict[str, tuple[int, int]] = {
    "1:1": (1024, 1024),
    "2:3": (832, 1216),
    "3:2": (1216, 832),
    "3:4": (832, 1216),
    "4:3": (1216, 832),
    "4:5": (832, 1024),
    "5:4": (1024, 832),
    "9:16": (768, 1344),
    "16:9": (1344, 768),
    "21:9": (1344, 576),
}

SIZE_SOURCE_USER = "user"
SIZE_SOURCE_LLM = "llm"
SIZE_SOURCE_PRESET = "preset"
SIZE_SOURCE_GLOBAL = "global"
SIZE_SOURCE_ADAPTER = "adapter"
SIZE_SOURCE_PRIORITY: dict[str, int] = {
    SIZE_SOURCE_ADAPTER: 1,
    SIZE_SOURCE_GLOBAL: 2,
    SIZE_SOURCE_PRESET: 3,
    SIZE_SOURCE_LLM: 4,
    SIZE_SOURCE_USER: 5,
}

_PIXEL_RESOLUTION_RE = re.compile(r"^\s*(\d+)\s*[×xX*]\s*(\d+)\s*$")
_ASPECT_RATIO_RE = re.compile(r"^\s*(\d+)\s*[:：]\s*(\d+)\s*$")


@dataclass(frozen=True)
class NovelAICanvas:
    """A fully resolved NovelAI V5 output canvas."""

    width: int
    height: int
    aspect_ratio: str
    orientation: str
    source: str = SIZE_SOURCE_ADAPTER

    def to_target_dict(self) -> dict[str, Any]:
        """Return the four-field target_canvas protocol for the cleaner."""
        return {
            "width": self.width,
            "height": self.height,
            "aspect_ratio": self.aspect_ratio,
            "orientation": self.orientation,
        }


def parse_pixel_resolution(value: Any) -> tuple[int, int] | None:
    """Parse ``WxH`` / ``W×H`` into integers without judging the limits."""
    match = _PIXEL_RESOLUTION_RE.match(str(value or ""))
    if not match:
        return None
    try:
        return int(match.group(1)), int(match.group(2))
    except ValueError:
        return None


def is_pixel_resolution_syntax(value: Any) -> bool:
    """Return whether the value has the explicit pixel-size syntax."""
    return _PIXEL_RESOLUTION_RE.match(str(value or "")) is not None


def canonical_pixel_resolution(value: Any) -> str | None:
    """Return the canonical ``W×H`` spelling when the value has pixel syntax."""
    dims = parse_pixel_resolution(value)
    if dims is None:
        return None
    return f"{dims[0]}×{dims[1]}"


def validate_novelai_pixel_size(width: int, height: int) -> str | None:
    """Validate custom pixel dimensions against the NAI request limits."""
    if (
        width < NOVELAI_MIN_SIDE
        or height < NOVELAI_MIN_SIDE
        or width > NOVELAI_MAX_SIDE
        or height > NOVELAI_MAX_SIDE
    ):
        return (
            f"NovelAI 分辨率宽高需在 {NOVELAI_MIN_SIDE}–{NOVELAI_MAX_SIDE} 像素之间"
            f"（收到 {width}×{height}）"
        )
    if width % NOVELAI_SIDE_MULTIPLE or height % NOVELAI_SIDE_MULTIPLE:
        return (
            f"NovelAI 分辨率宽高必须是 {NOVELAI_SIDE_MULTIPLE} 的倍数"
            f"（收到 {width}×{height}）"
        )
    if width * height > NOVELAI_MAX_PIXELS:
        return (
            f"NovelAI 分辨率总像素不能超过 {NOVELAI_MAX_PIXELS}"
            f"（收到 {width}×{height} = {width * height}）"
        )
    return None


def normalize_novelai_aspect_ratio(value: Any) -> tuple[str | None, str | None]:
    """Return a canonical supported aspect ratio or a validation error."""
    text = str(value or "").strip().replace("：", ":").replace(" ", "")
    if not text or text == UNSPECIFIED_OPTION:
        return None, None
    if text in SUPPORTED_ASPECT_RATIOS and text != UNSPECIFIED_OPTION:
        return text, None
    match = _ASPECT_RATIO_RE.match(text)
    if match and int(match.group(1)) > 0 and int(match.group(2)) > 0:
        return f"{int(match.group(1))}:{int(match.group(2))}", None
    return (
        None,
        f"NovelAI 宽高比无效：{text}。请使用 {'、'.join(x for x in SUPPORTED_ASPECT_RATIOS if x != UNSPECIFIED_OPTION)}",
    )


def _ratio_matches_canvas(aspect_ratio: str, width: int, height: int) -> bool:
    """Whether a requested ratio reasonably describes a pixel canvas."""
    match = _ASPECT_RATIO_RE.match(aspect_ratio)
    if not match or not width or not height:
        return False
    requested_width, requested_height = int(match.group(1)), int(match.group(2))
    # Orientation is a hard constraint: a 10% ratio tolerance must never turn
    # square 1:1 into a landscape 1024×960 canvas or vice versa.
    if orientation_for(requested_width, requested_height) != orientation_for(
        width, height
    ):
        return False
    requested = requested_width / requested_height
    actual = width / height
    return abs(actual / requested - 1.0) <= NOVELAI_ASPECT_TOLERANCE


def reduce_aspect_ratio(width: int, height: int) -> str:
    """Return the reduced, exact pixel aspect ratio (e.g. 1216×832 → 19:13)."""
    divisor = math.gcd(int(width), int(height))
    if divisor <= 0:
        return ""
    return f"{int(width) // divisor}:{int(height) // divisor}"


def orientation_for(width: int, height: int) -> str:
    """Return landscape / portrait / square from pixel dimensions."""
    if width > height:
        return "landscape"
    if width < height:
        return "portrait"
    return "square"


def _dynamic_dimensions_for_ratio(
    width_ratio: int, height_ratio: int
) -> tuple[int, int] | None:
    """Best-effort nearby legal size for an arbitrary positive ratio."""
    if width_ratio <= 0 or height_ratio <= 0:
        return None
    target = width_ratio / height_ratio
    best: tuple[float, int, tuple[int, int]] | None = None
    for width in range(NOVELAI_MIN_SIDE, NOVELAI_MAX_SIDE + 1, NOVELAI_SIDE_MULTIPLE):
        max_height = min(
            NOVELAI_MAX_SIDE,
            (NOVELAI_MAX_PIXELS // width // NOVELAI_SIDE_MULTIPLE)
            * NOVELAI_SIDE_MULTIPLE,
        )
        for height in range(NOVELAI_MIN_SIDE, max_height + 1, NOVELAI_SIDE_MULTIPLE):
            error = abs((width / height) / target - 1.0)
            candidate = (error, -(width * height), (width, height))
            if best is None or candidate < best:
                best = candidate
    return best[2] if best else None


def novelai_dimensions_for_aspect_ratio(
    aspect_ratio: Any,
) -> tuple[tuple[int, int] | None, str | None]:
    """Map an aspect ratio to a legal NAI canvas close to that ratio.

    Supported tool ratios use the documented preferred canvases.  Any other
    positive ``W:H`` ratio gets a nearby legal grid size as a safe fallback.
    """
    normalized, error = normalize_novelai_aspect_ratio(aspect_ratio)
    if error:
        return None, error
    if normalized is None:
        return None, None
    preferred = NOVELAI_ASPECT_CANVASES.get(normalized)
    if preferred:
        return preferred, None
    match = _ASPECT_RATIO_RE.match(normalized)
    if match:
        dims = _dynamic_dimensions_for_ratio(int(match.group(1)), int(match.group(2)))
        if dims:
            return dims, None
    return None, f"NovelAI 宽高比不受支持：{normalized}"


def validate_novelai_target_canvas(
    target_canvas: Any,
) -> tuple[NovelAICanvas | None, str | None]:
    """Validate a persisted/request target_canvas dictionary."""
    if not isinstance(target_canvas, dict):
        return None, "NovelAI target_canvas 缺失或格式无效"
    try:
        width = int(target_canvas.get("width"))
        height = int(target_canvas.get("height"))
    except (TypeError, ValueError):
        return None, "NovelAI target_canvas 的 width/height 无效"
    if error := validate_novelai_pixel_size(width, height):
        return None, error
    actual_ratio = reduce_aspect_ratio(width, height)
    orientation = orientation_for(width, height)
    supplied_ratio = target_canvas.get("aspect_ratio")
    if supplied_ratio and str(supplied_ratio) != actual_ratio:
        return None, (
            f"NovelAI target_canvas 宽高比 {supplied_ratio} 与像素尺寸 "
            f"{width}×{height} 不一致"
        )
    supplied_orientation = target_canvas.get("orientation")
    if supplied_orientation and str(supplied_orientation) != orientation:
        return None, (
            f"NovelAI target_canvas orientation={supplied_orientation} "
            f"与像素尺寸 {width}×{height} 不一致"
        )
    return NovelAICanvas(
        width=width,
        height=height,
        aspect_ratio=actual_ratio,
        orientation=orientation,
    ), None


def _size_source_priority(value: Any, default: int = 0) -> int:
    return SIZE_SOURCE_PRIORITY.get(str(value or "").strip().lower(), default)


def _size_compare_text(value: Any, *, resolution: bool = False) -> str:
    text = str(value or "").strip()
    if not text or text == UNSPECIFIED_OPTION:
        return text
    text = text.replace("：", ":").upper()
    if resolution:
        text = text.replace("X", "×").replace("*", "×")
    return re.sub(r"\s+", "", text)


def infer_size_sources(
    *,
    aspect_ratio: Any,
    resolution: Any,
    default_aspect_ratio: Any,
    default_resolution: Any,
    matched_presets: list[str] | tuple[str, ...] | None = None,
    presets: Any = None,
    explicit_aspect_ratio: Any = None,
    explicit_resolution: Any = None,
    explicit_source: str = SIZE_SOURCE_USER,
    explicit_aspect_source: str | None = None,
    explicit_resolution_source: str | None = None,
) -> dict[str, str]:
    """Attribute final size values to user/LLM/preset/global sources.

    This is used only after the caller has faithfully re-applied explicit
    values on top of template defaults.  It never turns a default into a user
    choice: an explicit value must match the final value to earn the explicit
    source.  Identical values in a matching preset are still attributed to the
    preset (which has higher priority than a global default).
    """

    names = list(matched_presets or [])
    source = str(explicit_source or SIZE_SOURCE_USER).strip().lower()
    if source not in SIZE_SOURCE_PRIORITY:
        source = SIZE_SOURCE_USER

    def field_source(override: str | None) -> str:
        candidate = str(override or "").strip().lower()
        return candidate if candidate in SIZE_SOURCE_PRIORITY else source

    def infer(
        value: Any,
        explicit: Any,
        default: Any,
        field: str,
    ) -> str:
        compare_value = _size_compare_text(value, resolution=field == "resolution")
        compare_explicit = _size_compare_text(
            explicit, resolution=field == "resolution"
        )
        if compare_explicit and compare_value == compare_explicit:
            return field_source(
                explicit_dimension_sources.get(field)
                if explicit_dimension_sources
                else None
            )
        if isinstance(presets, dict):
            for name in names:
                preset = presets.get(name)
                if preset is None:
                    continue
                preset_value = _size_compare_text(
                    getattr(preset, field, ""),
                    resolution=field == "resolution",
                )
                if preset_value and preset_value == compare_value:
                    return SIZE_SOURCE_PRESET
        compare_default = _size_compare_text(default, resolution=field == "resolution")
        if compare_default and compare_value == compare_default:
            return SIZE_SOURCE_GLOBAL
        if compare_value and compare_value != UNSPECIFIED_OPTION:
            # A non-default value that came through template resolution should
            # have matched a preset above; keep a safe attribution otherwise.
            return SIZE_SOURCE_PRESET
        return SIZE_SOURCE_GLOBAL

    explicit_dimension_sources = {
        "aspect_ratio": explicit_aspect_source,
        "resolution": explicit_resolution_source,
    }
    return {
        "aspect_ratio": infer(
            aspect_ratio,
            explicit_aspect_ratio,
            default_aspect_ratio,
            "aspect_ratio",
        ),
        "resolution": infer(
            resolution,
            explicit_resolution,
            default_resolution,
            "resolution",
        ),
    }


ORIENTATION_DEFAULT_ASPECT = {
    "landscape": "3:2",
    "portrait": "2:3",
    "square": "1:1",
}

_FRAME_ORIENTATION_PATTERNS: dict[str, tuple[str, ...]] = {
    "landscape": ("横图", "横版", "横屏", "横构图", "横向构图", "横向画幅"),
    "portrait": ("竖图", "竖版", "竖屏", "竖构图", "竖向构图", "竖向画幅"),
    "square": ("方图", "方形图", "方框图", "方幅", "方形构图", "正方形图", "正方形"),
}

_FRAME_NEGATION_RE = re.compile(
    r"(?:不要|别用|别选|不是|不想|而非|禁用|避免)[^，。；\n]{0,5}$"
)
_FRAME_REFERENCE_RE = re.compile(
    r"(?:参考图|参考|原图|输入图|素材图|示例图|图源|样图)[^，。；\n]{0,8}$"
)
_FRAME_TIME_AFTER_RE = re.compile(r"^(?:时|分|秒|点|左右|前后)")
_FRAME_TIME_BEFORE_RE = re.compile(
    r"(?:上午|下午|晚上|早上|凌晨|中午|傍晚|时间|点钟)[^，。；\n]{0,4}$"
)


def _skip_frame_mention(raw: str, start: int, end: int) -> bool:
    """Whether a frame-like mention belongs to refs/time/negation/other content."""
    before = raw[max(0, start - 16) : start]
    after = raw[end : end + 8].lstrip()
    return bool(
        _FRAME_NEGATION_RE.search(before)
        or _FRAME_REFERENCE_RE.search(before)
        or _FRAME_TIME_BEFORE_RE.search(before)
        or _FRAME_TIME_AFTER_RE.match(after)
    )


def detect_explicit_canvas_request(
    text: str,
) -> tuple[dict[str, str | None], str | None]:
    """Conservatively extract explicit framing requests from a user message.

    Only unambiguous framing words/ratios/pixel dimensions count.  Posture
    words such as 横躺、侧卧、全身 are intentionally not frame evidence.
    This is a fallback for an LLM that omitted a clearly stated user framing
    requirement; it is not a general prompt parser.
    """
    raw = str(text or "")
    if not raw.strip():
        return {"aspect_ratio": None, "orientation": None, "resolution": None}, None

    orientations: set[str] = set()
    for orientation, terms in _FRAME_ORIENTATION_PATTERNS.items():
        for term in terms:
            for match in re.finditer(re.escape(term), raw):
                if _skip_frame_mention(raw, match.start(), match.end()):
                    continue
                orientations.add(orientation)
    orientation = next(iter(orientations)) if len(orientations) == 1 else None

    ratios: set[str] = set()
    for match in re.finditer(r"(?<![\d.])(\d{1,2})\s*[:：]\s*(\d{1,2})(?![\d.])", raw):
        candidate = f"{int(match.group(1))}:{int(match.group(2))}"
        if candidate in SUPPORTED_ASPECT_RATIOS and candidate != UNSPECIFIED_OPTION:
            if _skip_frame_mention(raw, match.start(), match.end()):
                continue
            ratios.add(candidate)
    aspect = next(iter(ratios)) if len(ratios) == 1 else None

    pixels: set[str] = set()
    for match in re.finditer(r"(?<![\d.])(\d{2,4})\s*[×xX*]\s*(\d{2,4})(?![\d.])", raw):
        width, height = int(match.group(1)), int(match.group(2))
        if _skip_frame_mention(raw, match.start(), match.end()):
            continue
        if width >= NOVELAI_MIN_SIDE and height >= NOVELAI_MIN_SIDE:
            pixels.add(f"{width}×{height}")
    resolution = next(iter(pixels)) if len(pixels) == 1 else None

    if (
        aspect
        and orientation
        and orientation_for(*novelai_dimensions_for_aspect_ratio(aspect)[0])
        != orientation
    ):
        return (
            {
                "aspect_ratio": aspect,
                "orientation": orientation,
                "resolution": resolution,
            },
            (
                f"用户消息同时指定了 {aspect} 与“{orientation}”方向，画幅要求冲突；"
                "请让用户只保留一个明确画幅要求"
            ),
        )
    if resolution and orientation:
        width, height = parse_pixel_resolution(resolution) or (0, 0)
        if width and height and orientation_for(width, height) != orientation:
            return (
                {
                    "aspect_ratio": aspect,
                    "orientation": orientation,
                    "resolution": resolution,
                },
                (
                    f"用户消息的像素尺寸 {resolution} 与“{orientation}”方向冲突；"
                    "请让用户只保留一个明确画幅要求"
                ),
            )
    return {
        "aspect_ratio": aspect,
        "orientation": orientation,
        "resolution": resolution,
    }, None


def resolve_novelai_canvas(
    *,
    aspect_ratio: Any,
    resolution: Any,
    size_sources: dict[str, Any] | None = None,
) -> tuple[NovelAICanvas | None, str | None]:
    """Resolve the final NovelAI canvas with source-aware priority.

    Priority: user > LLM selected > preset default > global default >
    adapter fallback.  A higher-priority aspect ratio wins over a lower
    priority pixel resolution; a higher-priority pixel resolution wins over a
    lower priority aspect ratio.  Conflicting explicit user/LLM ratio and
    pixel choices are rejected instead of silently changing either one.
    """
    aspect, aspect_error = normalize_novelai_aspect_ratio(aspect_ratio)
    if aspect_error:
        return None, aspect_error
    pixel, resolution_error = normalize_novelai_resolution(resolution)
    if resolution_error:
        return None, resolution_error
    sources = size_sources if isinstance(size_sources, dict) else {}
    aspect_source = str(sources.get("aspect_ratio") or "").strip().lower()
    resolution_source = str(sources.get("resolution") or "").strip().lower()
    if aspect_source not in SIZE_SOURCE_PRIORITY:
        aspect_source = SIZE_SOURCE_USER if aspect else SIZE_SOURCE_GLOBAL
    if resolution_source not in SIZE_SOURCE_PRIORITY:
        resolution_source = SIZE_SOURCE_USER if pixel else SIZE_SOURCE_GLOBAL

    candidates: list[tuple[int, str, str]] = []
    if aspect:
        candidates.append(
            (_size_source_priority(aspect_source), "aspect", aspect_source)
        )
    if pixel:
        candidates.append(
            (_size_source_priority(resolution_source), "resolution", resolution_source)
        )
    if not candidates:
        width, height = NOVELAI_DEFAULT_SIZE
        return (
            NovelAICanvas(
                width=width,
                height=height,
                aspect_ratio=reduce_aspect_ratio(width, height),
                orientation=orientation_for(width, height),
                source=SIZE_SOURCE_ADAPTER,
            ),
            None,
        )

    top_priority = max(item[0] for item in candidates)
    top = [item for item in candidates if item[0] == top_priority]
    top_aspect = next((item[2] for item in top if item[1] == "aspect"), None)
    top_resolution = next((item[2] for item in top if item[1] == "resolution"), None)

    if top_aspect and top_resolution:
        dims = parse_pixel_resolution(pixel)
        if dims is None:  # defensive; normalize_novelai_resolution already parsed
            return None, f"NovelAI 分辨率无效：{resolution}"
        if _ratio_matches_canvas(aspect or "", dims[0], dims[1]):
            width, height = dims
            return (
                NovelAICanvas(
                    width=width,
                    height=height,
                    aspect_ratio=reduce_aspect_ratio(width, height),
                    orientation=orientation_for(width, height),
                    source=top_resolution or top_aspect,
                ),
                None,
            )
        if top_priority in {
            SIZE_SOURCE_PRIORITY[SIZE_SOURCE_USER],
            SIZE_SOURCE_PRIORITY[SIZE_SOURCE_LLM],
        }:
            return (
                None,
                (
                    f"NovelAI 宽高比 {aspect} 与像素尺寸 {pixel} 冲突；"
                    "请只保留一个画幅要求，或改成彼此一致的组合"
                ),
            )
        # Same-tier preset/global defaults are not an explicit user demand:
        # keep the concrete pixel size rather than breaking existing configs.
        width, height = dims
        return (
            NovelAICanvas(
                width=width,
                height=height,
                aspect_ratio=reduce_aspect_ratio(width, height),
                orientation=orientation_for(width, height),
                source=top_resolution or top_aspect,
            ),
            None,
        )

    if top_resolution:
        dims = parse_pixel_resolution(pixel)
        if dims is None:
            return None, f"NovelAI 分辨率无效：{resolution}"
        width, height = dims
        return (
            NovelAICanvas(
                width=width,
                height=height,
                aspect_ratio=reduce_aspect_ratio(width, height),
                orientation=orientation_for(width, height),
                source=top_resolution,
            ),
            None,
        )

    # top is the highest-priority aspect ratio.
    dims, dims_error = novelai_dimensions_for_aspect_ratio(aspect)
    if dims_error or dims is None:
        return None, dims_error or f"NovelAI 宽高比无效：{aspect}"
    width, height = dims
    return (
        NovelAICanvas(
            width=width,
            height=height,
            aspect_ratio=reduce_aspect_ratio(width, height),
            orientation=orientation_for(width, height),
            source=top[0][2],
        ),
        None,
    )


def normalize_novelai_resolution(value: Any) -> tuple[str | None, str | None]:
    """Return a canonical NAI pixel resolution or a validation error.

    Generic tiers (1K/2K/etc.) are not NAI pixel sizes; they are treated as
    unspecified so the adapter can choose by aspect ratio. An explicit unknown
    or out-of-spec pixel size returns an error instead of silently falling back.
    """
    text = str(value or "").strip()
    if not text or text == UNSPECIFIED_OPTION:
        return None, None
    if text in NOVELAI_GENERIC_TIERS:
        return None, None

    normalized = text.upper().replace("X", "×").replace("*", "×")
    if normalized in SUPPORTED_RESOLUTIONS:
        return normalized, None

    dims = parse_pixel_resolution(text)
    if dims is not None:
        width, height = dims
        if error := validate_novelai_pixel_size(width, height):
            return None, error
        return f"{width}×{height}", None

    return (
        None,
        (
            f"NovelAI 分辨率无效：{text}。请使用 832×1216、1216×832、1024×1024、"
            "512×768、768×512，或自定义 宽×高（64–1600、64 的倍数、总像素≤1048576）"
        ),
    )


def normalize_requested_resolution(
    value: Any,
    adapter_type: AdapterType | None,
) -> tuple[str | None, str | None]:
    """Validate a requested resolution in the context of the active adapter."""
    if adapter_type == AdapterType.NOVELAI:
        return normalize_novelai_resolution(value)

    text = str(value or "").strip()
    if not text or text == UNSPECIFIED_OPTION:
        return None, None
    if text in SUPPORTED_RESOLUTIONS:
        return text, None
    if is_pixel_resolution_syntax(text):
        return None, "自定义宽高目前仅经验证用于 NovelAI；当前模型未声明支持该规格"
    return None, None


__all__ = (
    "NOVELAI_ASPECT_CANVASES",
    "NOVELAI_ASPECT_TOLERANCE",
    "NOVELAI_DEFAULT_SIZE",
    "NOVELAI_GENERIC_TIERS",
    "NOVELAI_MAX_PIXELS",
    "NOVELAI_MAX_SIDE",
    "NOVELAI_MAX_STEPS",
    "NOVELAI_MIN_SIDE",
    "NOVELAI_SIDE_MULTIPLE",
    "ORIENTATION_DEFAULT_ASPECT",
    "SIZE_SOURCE_ADAPTER",
    "SIZE_SOURCE_GLOBAL",
    "SIZE_SOURCE_LLM",
    "SIZE_SOURCE_PRESET",
    "SIZE_SOURCE_PRIORITY",
    "SIZE_SOURCE_USER",
    "NovelAICanvas",
    "canonical_pixel_resolution",
    "detect_explicit_canvas_request",
    "infer_size_sources",
    "is_pixel_resolution_syntax",
    "normalize_novelai_aspect_ratio",
    "normalize_novelai_resolution",
    "normalize_requested_resolution",
    "novelai_dimensions_for_aspect_ratio",
    "orientation_for",
    "parse_pixel_resolution",
    "reduce_aspect_ratio",
    "resolve_novelai_canvas",
    "validate_novelai_pixel_size",
    "validate_novelai_target_canvas",
)
