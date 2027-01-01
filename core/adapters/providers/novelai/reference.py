"""NovelAI Outfit Reference constants and strength validation."""

from __future__ import annotations

import math
from typing import Any

OUTFIT_STRENGTH_MIN = 1.0
OUTFIT_STRENGTH_MAX = 1.5
OUTFIT_STRENGTH_DEFAULT = 1.0
OUTFIT_REFERENCE_CAPTION = "costume"
CHARACTER_REFERENCE_CAPTION = "character"
CHARACTER_REFERENCE_STRENGTH = 1.5


def normalize_outfit_strength(value: Any) -> tuple[float | None, str | None]:
    """Validate the NAI Outfit Reference strength range (1.0–1.5)."""
    if value is None or value == "":
        return OUTFIT_STRENGTH_DEFAULT, None
    try:
        strength = float(value)
    except (TypeError, ValueError):
        return None, "NovelAI 服装参考强度需为 1.0–1.5 的数字"
    if not math.isfinite(strength) or not (
        OUTFIT_STRENGTH_MIN <= strength <= OUTFIT_STRENGTH_MAX
    ):
        return None, (
            f"NovelAI 服装参考强度需在 {OUTFIT_STRENGTH_MIN:g}–"
            f"{OUTFIT_STRENGTH_MAX:g} 之间（收到 {value}）"
        )
    return strength, None


__all__ = (
    "CHARACTER_REFERENCE_CAPTION",
    "CHARACTER_REFERENCE_STRENGTH",
    "OUTFIT_REFERENCE_CAPTION",
    "OUTFIT_STRENGTH_DEFAULT",
    "OUTFIT_STRENGTH_MAX",
    "OUTFIT_STRENGTH_MIN",
    "normalize_outfit_strength",
)
