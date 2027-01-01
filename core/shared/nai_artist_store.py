"""Local optional artist catalog; never writes into the installed plugin code."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from threading import RLock
from typing import Any

from .atomic import write_atomic
from .nai_artist_pool import CATALOG_PATH, CATEGORY_IDS, extract_artist_tags

_MAX_BYTES = 512 * 1024
_MAX_TAG_LENGTH = 200
_MAX_TAGS_PER_GROUP = 500


class CatalogConflict(ValueError):
    """A newer save superseded the editor revision."""


def _validated(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("version") != 2:
        raise ValueError("NAI 画师库版本无效")
    groups = data.get("categories")
    if not isinstance(groups, dict) or set(groups) != set(CATEGORY_IDS):
        raise ValueError("NAI 画师库必须包含 A–O 分类")
    clean = {}
    for code in CATEGORY_IDS:
        group = groups[code]
        if not isinstance(group, dict):
            raise ValueError(f"分类 {code} 无效")  # noqa: TRY004
        label, tags = group.get("label"), group.get("tags")
        if not isinstance(label, str) or not label.strip() or len(label) > 200:
            raise ValueError(f"分类 {code} 的说明无效")
        if not isinstance(tags, list) or len(tags) > _MAX_TAGS_PER_GROUP:
            raise ValueError(
                f"分类 {code} 的标签必须为列表，最多 {_MAX_TAGS_PER_GROUP} 项"
            )
        seen = set()
        for tag in tags:
            if (
                not isinstance(tag, str)
                or not tag
                or len(tag) > _MAX_TAG_LENGTH
                or not all(c.isprintable() for c in tag)
                or extract_artist_tags(tag) != [tag]
            ):
                raise ValueError(f"分类 {code} 包含无效标签；请逐行输入 artist:名称")
            key = " ".join(tag.casefold().split())
            if key in seen:
                raise ValueError(f"分类 {code} 包含重复标签")
            seen.add(key)
        clean[code] = {"label": label, "tags": tags.copy()}
    return {"version": 2, "categories": clean}


def _encode(data: dict[str, Any]) -> bytes:
    result = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(result) > _MAX_BYTES:
        raise ValueError("NAI 画师库超过 512 KiB")
    return result


class ArtistCatalogStore:
    """One shared store; snapshots don't depend on subsequent edits."""

    def __init__(self, data_dir: Path, *, bundled: Path = CATALOG_PATH):
        self.path = Path(data_dir) / "nai_artist_catalog.json"
        self.bundled = bundled
        self._lock = RLock()

    def _read(self) -> tuple[dict[str, Any], str]:
        # Fall back to the installed catalog only when no override exists.
        # A corrupt saved override is an explicit error, not a silent reset.
        try:
            with self.path.open("rb") as file:
                raw = file.read(_MAX_BYTES + 1)
        except FileNotFoundError:
            with self.bundled.open("rb") as file:
                raw = file.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise ValueError("NAI 画师库超过 512 KiB")
        data = _validated(json.loads(raw))
        return data, hashlib.sha256(raw).hexdigest()

    def snapshot(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return self._read()[0]["categories"]

    def read(self) -> dict[str, Any]:
        with self._lock:
            data, revision = self._read()
            return {**data, "revision": revision}

    def save(self, revision: str, tags: Any) -> dict[str, Any]:
        if not isinstance(revision, str) or len(revision) != 64:
            raise ValueError("请先读取画师库版本")
        if not isinstance(tags, dict) or set(tags) != set(CATEGORY_IDS):
            raise ValueError("保存必须包含 A–O 分类")
        with self._lock:
            current, actual_revision = self._read()
            if actual_revision != revision:
                raise CatalogConflict("画师库已被其他页面更新，请重新加载后保存")
            data = _validated(
                {
                    "version": 2,
                    "categories": {
                        code: {"label": group["label"], "tags": tags[code]}
                        for code, group in current["categories"].items()
                    },
                }
            )
            raw = _encode(data)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(self.path, raw)
            return {**data, "revision": hashlib.sha256(raw).hexdigest()}
