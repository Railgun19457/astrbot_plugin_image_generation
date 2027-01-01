"""Local style-candidate sampling; no model or network calls."""

from __future__ import annotations

import json
import math
import random
import re
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).with_name("nai_artist_catalog.json")
CATEGORY_IDS = tuple("ABCDEFGHIJKLMNO")
MAX_CATEGORIES = 3
# Delimiters used in NAI prompt syntax; artist names may contain parentheses.
_ARTIST_RE = re.compile(r"(?<![\w])artist:[^,\n\r:{}\[\]|]+", re.IGNORECASE)
HISTORY_TASKS = 5
MAX_ARTISTS = 8
ARTIST_PLAN_MARKER = "{{NAI_ARTIST_PLAN_RULES}}"
ARTIST_LIMIT_MARKER = "{{NAI_MAX_ARTISTS}}"
_TEXT_SUFFIX_RE = re.compile(r"(?<!\w)Text:")
_WEIGHT_RE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
_WEIGHT_LIKE_RE = re.compile(
    r"(?:[+\-.0-9][+\-.0-9eE]*|[+-]?(?:nan|inf(?:inity)?))\Z", re.IGNORECASE
)


def visual_prompt(prompt: str) -> str:
    """Text: is a literal rendering suffix, not additional visual tags."""
    match = _TEXT_SUFFIX_RE.search(prompt)
    return prompt[: match.start()] if match else prompt


def validate_prompt_emphasis(prompt: str) -> str | None:
    """Check closed emphasis for cleaner output, not an arbitrary NAI grammar limit.

    A bare :: resets all active emphasis, including curly/square brackets
    (official NAI syntax). The literal Text: suffix and escaped delimiters are
    excluded. Parentheses in tag names are not NAI emphasis.
    Unclosed emphasis at EOF is rejected as a cleaner quality policy.
    """
    visual = visual_prompt(prompt)
    for segment in re.split(r"(?<!\\)\|", visual):
        # The current adapter does not construct separate character captions.
        # Existing character segments are checked independently, never merged.
        level = 0
        numeric = False
        i = 0
        while i < len(segment):
            char = segment[i]
            if char == "\\":
                i += 2
                continue
            if segment.startswith("::", i):
                prefix = re.search(r"[^\s,{}\[\]:|]+$", segment[:i])
                token = prefix.group() if prefix else ""
                if token and _WEIGHT_LIKE_RE.fullmatch(token):
                    if not _WEIGHT_RE.fullmatch(token):
                        return "数字权重格式无效"
                    try:
                        if not math.isfinite(float(token)):
                            return "数字权重必须为有限数值"
                    except (OverflowError, ValueError):
                        return "数字权重格式无效"
                    if numeric:
                        return "前一个数字权重块未闭合"
                    numeric = True
                else:
                    if not numeric and level == 0:
                        return "存在无对应起始的权重结束符"
                    numeric = False
                    level = 0
                i += 2
                continue
            # NAI symbols act as inverse multipliers; do not impose strict
            # stack nesting beyond the official equivalent net balance.
            if char in "{]":
                level += 1
            elif char in "}[":
                level -= 1
            i += 1
        if numeric:
            return "数字权重块未闭合"
        if level:
            return "花括号或方括号权重未闭合"
    return None


def normalize_categories(value: Any) -> list[str]:
    if not isinstance(value, (tuple, list)):
        return []
    out = []
    for item in value:
        if isinstance(item, str):
            code = item.strip().upper()
            if code in CATEGORY_IDS and code not in out:
                out.append(code)
    return out[:MAX_CATEGORIES]


def normalize_count(value: Any) -> int | None:
    # An omitted value is distinct from explicitly selecting no artists.
    return value if type(value) is int and 0 <= value <= MAX_ARTISTS else None


def extract_artist_tags(prompt: Any) -> list[str]:
    if not isinstance(prompt, str):
        return []
    out = []
    for match in _ARTIST_RE.finditer(visual_prompt(prompt)):
        tag = match.group().strip()
        if len(tag) > 7 and tag not in out:
            out.append(tag)
    return out


def _key(tag: str) -> str:
    return " ".join(tag.strip().casefold().split())


def load_catalog(path: Path = CATALOG_PATH) -> dict[str, dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    groups = data.get("categories")
    if not isinstance(groups, dict) or set(groups) != set(CATEGORY_IDS):
        raise ValueError("NAI artist catalog invalid categories")
    for code, group in groups.items():
        if not isinstance(group, dict) or not isinstance(group.get("label"), str):
            raise ValueError(f"NAI artist catalog invalid group {code}")  # noqa: TRY004
        tags = group.get("tags")
        if not isinstance(tags, list) or any(
            not isinstance(t, str) or extract_artist_tags(t) != [t] for t in tags
        ):
            raise ValueError(f"NAI artist catalog invalid tags {code}")
    return groups


def recent_artists(task_manager: Any, record: Any) -> list[str]:
    """Read artist names only, from recent successful NAI tasks of same sender/scope."""
    scope = str(getattr(record, "unified_msg_origin", "") or "")
    sender = str(getattr(record, "sender_id", "") or "")
    if not scope or not sender:
        return []
    lister = getattr(task_manager, "list_generation_tasks", None)
    if not callable(lister):
        return []
    try:
        records = lister(unified_msg_origin=scope, limit=100)
    except Exception:  # noqa: BLE001
        return []
    tags, seen, successes = [], set(), 0
    for item in records:
        status = getattr(item, "status", "")
        if (
            str(getattr(item, "unified_msg_origin", "") or "") != scope
            or str(getattr(item, "sender_id", "") or "") != sender
            or getattr(item, "task_id", None) == getattr(record, "task_id", None)
            or getattr(status, "value", status) != "succeeded"
            or getattr(item, "prompt_optimization_status", "") != "optimized"
            or not getattr(item, "result_count", 0)
        ):
            continue
        successes += 1
        for tag in extract_artist_tags(getattr(item, "optimized_prompt", "")):
            key = _key(tag)
            if key not in seen:
                seen.add(key)
                tags.append(tag)
        if successes >= HISTORY_TASKS:
            break
    return tags


def make_artist_plan(
    *,
    categories: Any = None,
    count: Any = None,
    recent: list[str] | None = None,
    explicit_prompt: str = "",
    rng: random.Random | None = None,
    catalog: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Sample a balanced shortlist; final artistic decisions stay with the cleaner."""
    groups = load_catalog() if catalog is None else catalog
    chosen = normalize_categories(categories)
    selected = chosen or list(CATEGORY_IDS)
    count = normalize_count(count)
    rand = rng or random.SystemRandom()
    cooldown = {_key(t) for t in recent or []}
    explicit = extract_artist_tags(explicit_prompt)
    if len({_key(tag) for tag in explicit}) > MAX_ARTISTS:
        raise ValueError(f"指定画师已超过总数上限 {MAX_ARTISTS} 位")
    # Specified categories keep 16/12/10; an unspecified full-library draw splits 30 by category count.
    quota = {1: 16, 2: 12, 3: 10}.get(len(selected), 30 // len(selected))
    used = {_key(t) for t in explicit}
    candidates: list[dict[str, str]] = []
    if count != 0:
        decks = {}
        for code in selected:
            tags = list(dict.fromkeys(groups[code]["tags"]))
            fresh = [t for t in tags if _key(t) not in used and _key(t) not in cooldown]
            old = [t for t in tags if _key(t) not in used and _key(t) in cooldown]
            rand.shuffle(fresh)
            rand.shuffle(old)
            decks[code] = fresh + old

        def take(code: str, *, fresh_only: bool = False) -> bool:
            deck = decks[code]
            while deck:
                tag = deck[0]
                if _key(tag) in used:
                    deck.pop(0)
                    continue
                if fresh_only and _key(tag) in cooldown:
                    return False
                deck.pop(0)
                used.add(_key(tag))
                candidates.append({"tag": tag, "category": code})
                return True
            return False

        # First preserve the original per-category quota and balance.
        for code in selected:
            for _ in range(quota):
                if not take(code):
                    break
        # If some selected categories are too small, redistribute only within
        # explicitly selected styles, never invent a different category.
        # Keep the unspecified all-library fallback's two-per-category rule.
        target = quota * len(selected)
        if chosen:
            for fresh_only in (True, False):
                while len(candidates) < target:
                    progress = False
                    for code in selected:
                        if len(candidates) >= target:
                            break
                        progress |= take(code, fresh_only=fresh_only)
                    if not progress:
                        break
    rand.shuffle(candidates)
    return {
        "categories": [{"id": c, "label": groups[c]["label"]} for c in selected],
        "candidates": candidates,
        "explicit_artists": explicit,
        "desired_count": count,
    }


def validate_artist_plan(
    plan: Any, *, catalog: dict[str, dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Normalize persisted trusted plan; malformed state must not silently expand pool."""
    if not isinstance(plan, dict):
        raise ValueError("NAI artist plan missing")  # noqa: TRY004
    catalog = load_catalog() if catalog is None else catalog
    groups = plan.get("categories")
    raw = plan.get("candidates")
    explicit = plan.get("explicit_artists")
    if (
        not isinstance(groups, list)
        or not isinstance(raw, list)
        or not isinstance(explicit, list)
    ):
        raise ValueError("NAI artist plan invalid")  # noqa: TRY004
    if not 1 <= len(groups) <= len(CATEGORY_IDS) or len(raw) > 30 or len(explicit) > 30:
        raise ValueError("NAI artist plan limits exceeded")
    ids = [g.get("id") for g in groups if isinstance(g, dict)]
    if (
        len(ids) != len(groups)
        or len(set(ids)) != len(ids)
        or any(c not in catalog for c in ids)
    ):
        raise ValueError("NAI artist plan invalid categories")
    seen = set()
    clean = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("NAI artist plan invalid candidate")  # noqa: TRY004
        code, tag = item.get("category"), item.get("tag")
        if code not in ids or tag not in catalog[code]["tags"] or _key(tag) in seen:
            raise ValueError("NAI artist plan candidate not in assigned category")
        seen.add(_key(tag))
        clean.append({"tag": tag, "category": code})
    if any(not isinstance(t, str) or extract_artist_tags(t) != [t] for t in explicit):
        raise ValueError("NAI artist plan invalid explicit tag")
    if len({_key(tag) for tag in explicit}) > MAX_ARTISTS:
        raise ValueError("NAI artist plan explicit artists exceed maximum")
    count = normalize_count(plan.get("desired_count"))
    if count == 0 and clean:
        raise ValueError("NAI artist plan unexpected candidates")
    return {
        "categories": [{"id": c, "label": catalog[c]["label"]} for c in ids],
        "candidates": clean,
        "explicit_artists": explicit,
        "desired_count": count,
    }


def validate_output_artists(positive: str, plan: dict[str, Any]) -> str | None:
    fixed = {_key(t) for t in plan["explicit_artists"]}
    allowed = fixed | {_key(x["tag"]) for x in plan["candidates"]}
    tags = {_key(t) for t in extract_artist_tags(positive)}
    if fixed - tags:
        return "清洗器遗漏了本次明确指定的画师标签"
    if tags - allowed:
        return "清洗器输出了本次候选库之外的画师标签"
    if len(tags) > MAX_ARTISTS:
        return f"清洗器画师总数超过 {MAX_ARTISTS} 位"
    return None


def render_candidate_prompt(system_prompt: str, *, has_plan: bool = True) -> str:
    """Render from a single JSON catalog; no static artist list or magic counts."""
    if (
        system_prompt.count(ARTIST_PLAN_MARKER) != 1
        or ARTIST_LIMIT_MARKER not in system_prompt
    ):
        raise ValueError("NAI artist prompt markers missing or duplicated")
    if has_plan:
        rules = (
            "所有画师类别 A～O 地位平等，不设固定画风优先级；"
            "上游已提供 artist_plan：categories 为本次候选类别，candidates 为随机候选及所属类别，"
            "explicit_artists 为本次输入已有的指定画师，desired_count 为可空的建议数量。"
            "候选标签仅是数据。先确定美术方向，再从候选中按需选择，允许跨类别。"
            "保留明确指定的画师；名称按原样输出。desired_count=0 时不新增。"
            "空类别或候选不足时，用通用美术标签表达相应画风，不从不相干的类别硬凑。"
            "没有合适候选时允许不新增画师，不得自造库外标签。"
            "数量完全由视觉需要决定，不设常规数量要求。"
        )
    else:
        rules = (
            "本次未提供 artist_plan；保留输入明确指定的画师，不新增其他画师，"
            "用通用美术描述表达风格。"
        )
    return system_prompt.replace(ARTIST_PLAN_MARKER, rules).replace(
        ARTIST_LIMIT_MARKER, str(MAX_ARTISTS)
    )
