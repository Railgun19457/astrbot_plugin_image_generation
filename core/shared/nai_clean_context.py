"""Build optional metadata context for the NovelAI prompt cleaner.

The cleaner receives only text and already-known metadata. Reference image
bytes/Base64 must never be added to this context.
"""

from __future__ import annotations

import re
from typing import Any

from ..adapters.providers.novelai.reference import (
    CHARACTER_REFERENCE_CAPTION,
    CHARACTER_REFERENCE_STRENGTH,
)
from .nai_artist_pool import normalize_categories, normalize_count


def _text(value: Any, *, limit: int = 4000) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _unique_strings(
    values: Any, *, limit: int = 50, item_limit: int = 200
) -> list[str]:
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple, set)):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = _text(value, limit=item_limit)
        if item and item not in seen:
            seen.add(item)
            result.append(item)
            if len(result) >= limit:
                break
    return result


def build_prompt_sources(
    *,
    persona_prompts: list[str] | None = None,
    persona_names: list[str] | None = None,
    preset_prompts: list[str] | None = None,
    preset_names: list[str] | None = None,
    extra_prompt: str | None = None,
    style_preset: str | None = None,
    style_body: str | None = None,
    extra_sources: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Return original prompt fragments in their existing assembly order.

    Names are attached only when the plugin already has an aligned name for
    that fragment. No priority is invented: the source order mirrors
    ``build_generation_prompt`` (persona -> preset -> user prompt -> style).
    """
    sources: list[dict[str, Any]] = []

    def add_group(kind: str, parts: Any, names: Any) -> None:
        if not isinstance(parts, (list, tuple)):
            return
        name_list = list(names) if isinstance(names, (list, tuple)) else []
        aligned_names = name_list if len(name_list) == len(parts) else []
        for index, raw_part in enumerate(parts):
            text = _text(raw_part)
            if not text:
                continue
            item: dict[str, Any] = {"source": kind}
            name = _text(aligned_names[index], limit=200) if aligned_names else ""
            if name:
                item["name"] = name
            item["text"] = text
            item["order"] = len(sources) + 1
            sources.append(item)

    add_group("persona", persona_prompts, persona_names)
    add_group("preset", preset_prompts, preset_names)
    extra = _text(extra_prompt)
    if extra:
        sources.append({"source": "user", "text": extra, "order": len(sources) + 1})
    style = _text(style_preset, limit=200)
    body = _text(style_body)
    if style and body:
        sources.append(
            {
                "source": "style",
                "name": style,
                "text": body,
                "order": len(sources) + 1,
            }
        )
    if isinstance(extra_sources, (list, tuple)):
        for raw in extra_sources:
            if not isinstance(raw, dict):
                continue
            item = _normalize_source(raw)
            if item:
                item.setdefault("order", len(sources) + 1)
                sources.append(item)
    return sources


_PRESERVED_FEATURE_PATTERNS = (
    re.compile(r"保留([^。\n]+?)(?:等)?(?:核心|重要)?(?:外观)?识别特征"),
    re.compile(r"锁定(?:角色)?(?:特征|标签)?\s*[:：]\s*([^\n。]+)"),
)


def extract_locked_tags(fragments: list[str] | tuple[str, ...] | None) -> list[str]:
    """Extract only explicitly marked preserved character features.

    Existing templates sometimes say e.g. "保留银色短发、眼镜和红色发饰等核心
    识别特征". Only such explicit wording is used; identity prose without a
    clear lock/preserve marker is not turned into invented tags.
    """
    tags: list[str] = []
    seen: set[str] = set()
    if not isinstance(fragments, (list, tuple)):
        return tags
    for fragment in fragments:
        text = _text(fragment)
        if not text:
            continue
        for pattern in _PRESERVED_FEATURE_PATTERNS:
            for match in pattern.finditer(text):
                chunk = match.group(1).strip()
                for raw_item in re.split(r"[、，,]\s*|和", chunk):
                    item = raw_item.strip(" ：:。;；")
                    if not item or len(item) > 80 or item in seen:
                        continue
                    seen.add(item)
                    tags.append(item)
                    if len(tags) >= 30:
                        return tags
    return tags


def collect_locked_tags(
    *,
    persona_names: list[str] | None = None,
    personas: Any = None,
    fragments: list[str] | tuple[str, ...] | None = None,
) -> list[str]:
    """Prefer configured explicit persona locked_tags; regex is fallback/supplement."""
    explicit: list[str] = []
    if isinstance(personas, dict):
        for name in persona_names or []:
            persona = personas.get(name)
            raw = getattr(persona, "locked_tags", None)
            if raw is None and isinstance(persona, dict):
                raw = persona.get("locked_tags")
            explicit.extend(_unique_strings(raw, limit=30, item_limit=80))
    return _unique_strings(
        [*explicit, *extract_locked_tags(fragments or [])],
        limit=30,
        item_limit=80,
    )


def build_reference_metadata(
    *,
    image_count: int,
    reference_mode: str,
    outfit_reference_count: int = 0,
    outfit_reference_strength: float = 1.0,
    img2img_strength: float = 0.55,
) -> list[dict[str, Any]]:
    """Summarize enabled references by purpose/strength/known text only.

    No per-image visual descriptions exist in the plugin, so none are
    invented. Base64/bytes are never read or returned here.
    """
    try:
        total = max(0, int(image_count or 0))
    except (TypeError, ValueError):
        total = 0
    if total <= 0:
        return []
    mode = str(reference_mode or "").strip().lower()
    if mode == "nai_img2img":
        try:
            strength = max(0.05, min(0.95, float(img2img_strength)))
        except (TypeError, ValueError):
            strength = 0.55
        return [
            {
                "type": "img2img_source",
                "count": 1,
                "strength": strength,
                "description": "图生图源图；仅使用第一张参考图，按目标画幅居中裁切后输入",
            }
        ]
    if mode != "nai_precise":
        return []
    try:
        outfit_count = max(0, min(int(outfit_reference_count or 0), total))
    except (TypeError, ValueError):
        outfit_count = 0
    normal_count = total - outfit_count
    references: list[dict[str, Any]] = []
    if normal_count:
        references.append(
            {
                "type": "character",
                "count": normal_count,
                "strength": CHARACTER_REFERENCE_STRENGTH,
                "caption": CHARACTER_REFERENCE_CAPTION,
                "description": "纯角色参考，不锁画风及服装",
            }
        )
    if outfit_count:
        try:
            outfit_strength = float(outfit_reference_strength)
        except (TypeError, ValueError):
            outfit_strength = 1.0
        references.append(
            {
                "type": "outfit",
                "count": outfit_count,
                "strength": outfit_strength,
                "caption": "costume",
                "description": "Outfit Reference；仅作服装参考",
            }
        )
    return references


_REFERENCE_KEYS = ("type", "count", "strength", "caption", "description")
_SOURCE_KEYS = ("source", "name", "text", "order")


def _normalize_source(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    item: dict[str, Any] = {}
    for key in _SOURCE_KEYS:
        value = raw.get(key)
        if key == "order":
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                item[key] = value
            continue
        text = _text(value)
        if text:
            item[key] = text
    if not item.get("text"):
        return {}
    return item


def _normalize_reference(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    item: dict[str, Any] = {}
    for key in _REFERENCE_KEYS:
        value = raw.get(key)
        if key == "count":
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                item[key] = value
            continue
        if key == "strength":
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                item[key] = float(value)
            continue
        text = _text(value, limit=500)
        if text:
            item[key] = text
    if not item.get("type"):
        return {}
    return item


def build_nai_clean_context(
    *,
    style_preset: Any = None,
    locked_tags: Any = None,
    references: Any = None,
    sources: Any = None,
    artist_categories: Any = None,
    artist_count: Any = None,
    artist_plan: Any = None,
) -> dict[str, Any]:
    """Normalize optional cleaner fields; omit missing/empty/unsupported data."""
    context: dict[str, Any] = {}
    style = _text(style_preset, limit=200)
    if style:
        context["style_preset"] = style
    tags = _unique_strings(locked_tags, limit=30, item_limit=80)
    if tags:
        context["locked_tags"] = tags
    if isinstance(references, (list, tuple)):
        normalized_refs = [_normalize_reference(item) for item in references]
        normalized_refs = [item for item in normalized_refs if item]
        if normalized_refs:
            context["references"] = normalized_refs
    if isinstance(sources, (list, tuple)):
        normalized_sources = [_normalize_source(item) for item in sources]
        normalized_sources = [item for item in normalized_sources if item]
        if normalized_sources:
            # Re-number only when items were filtered, keeping supplied order.
            for index, item in enumerate(normalized_sources, 1):
                item.setdefault("order", index)
            context["sources"] = normalized_sources
    categories = normalize_categories(artist_categories)
    if categories:
        context["artist_categories"] = categories
    count = normalize_count(artist_count)
    if count is not None:
        context["artist_count"] = count
    if isinstance(artist_plan, dict):
        # Only reused from durable task state. Validated before model invocation.
        context["artist_plan"] = dict(artist_plan)
    return context


def _img2img_strength(generator: Any) -> float:
    try:
        extra = getattr(getattr(generator, "adapter_config", None), "extra", {}) or {}
        value = float(extra.get("img2img_strength", 0.55))
    except (TypeError, ValueError, AttributeError):
        value = 0.55
    return max(0.05, min(0.95, value))


def add_reference_metadata(
    context: dict[str, Any] | None,
    *,
    generator: Any,
    image_count: int,
    reference_mode: str,
    outfit_reference_count: int = 0,
    outfit_reference_strength: float = 1.0,
) -> dict[str, Any]:
    """Attach reference metadata to an existing context without mutating it."""
    updated = dict(context or {})
    references = build_reference_metadata(
        image_count=image_count,
        reference_mode=reference_mode,
        outfit_reference_count=outfit_reference_count,
        outfit_reference_strength=outfit_reference_strength,
        img2img_strength=_img2img_strength(generator),
    )
    if references:
        updated["references"] = references
    else:
        updated.pop("references", None)
    return build_nai_clean_context(
        style_preset=updated.get("style_preset"),
        locked_tags=updated.get("locked_tags"),
        references=updated.get("references"),
        sources=updated.get("sources"),
        artist_categories=updated.get("artist_categories"),
        artist_count=updated.get("artist_count"),
        artist_plan=updated.get("artist_plan"),
    )


__all__ = (
    "add_reference_metadata",
    "build_nai_clean_context",
    "build_prompt_sources",
    "build_reference_metadata",
    "collect_locked_tags",
    "extract_locked_tags",
)
