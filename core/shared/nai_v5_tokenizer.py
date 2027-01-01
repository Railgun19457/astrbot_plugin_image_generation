"""Local NovelAI Diffusion V5 Full prompt tokenizer (Qwen byte-level BPE).

The V5 Full base prompt budget is about 1,471 effective tokens.  Counting the
cleaner caller's completion tokens (or truncating a prompt by character count)
is not equivalent.  The asset bundled next to this module is the tokenizer
used by the V5 web client, sourced from the pinned
``novelai-bridge/tokenizer-assets`` snapshot (Qwen3.5-35B-A3B tokenizer,
Apache-2.0).  See ``nai_v5_qwen_tokenizer.SOURCE.txt``.

``tiktoken`` is already available in the AstrBot runtime.  If it is missing or
the asset cannot be loaded, callers must stop rather than silently skipping the
length validation.
"""

from __future__ import annotations

import gzip
import json
import threading
from pathlib import Path
from typing import Any

NAI_V5_FULL_TOKEN_LIMIT = 1471
NAI_V5_QWEN_TOKENIZER_PATH = (
    Path(__file__).resolve().parent / "nai_v5_qwen_tokenizer.json.gz"
)


class NAIV5TokenizerUnavailable(RuntimeError):
    """Raised when the local NAI V5 tokenizer cannot be loaded."""


def _gpt2_byte_decoder() -> dict[str, int]:
    bs = (
        list(range(ord("!"), ord("~") + 1))
        + list(range(ord("¡"), ord("¬") + 1))
        + list(range(ord("®"), ord("ÿ") + 1))
    )
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return {chr(c): b for b, c in zip(bs, cs)}


def _find_regex_pattern(node: Any) -> str:
    if isinstance(node, dict):
        if isinstance(node.get("Regex"), str):
            return node["Regex"]
        for value in node.values():
            found = _find_regex_pattern(value)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find_regex_pattern(value)
            if found:
                return found
    return ""


class NAIV5TokenCounter:
    """Count prompts with the V5 tokenizer rather than chat completion tokens."""

    def __init__(self, asset_path: Path | None = None):
        self.asset_path = Path(asset_path or NAI_V5_QWEN_TOKENIZER_PATH)
        self._encoding: Any = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        if self._encoding is not None:
            return self._encoding
        with self._lock:
            if self._encoding is not None:
                return self._encoding
            try:
                import tiktoken
            except Exception as exc:
                raise NAIV5TokenizerUnavailable(
                    "NAI V5 tokenizer 依赖 tiktoken 不可用，已停止生图"
                ) from exc
            try:
                data = json.loads(gzip.decompress(self.asset_path.read_bytes()))
                model = data.get("model") or {}
                vocab = model.get("vocab") or {}
                pattern = _find_regex_pattern(data.get("pre_tokenizer"))
                if not isinstance(vocab, dict) or not vocab or not pattern:
                    raise ValueError("tokenizer asset 缺少 vocab 或 pre_tokenizer")
                decoder = _gpt2_byte_decoder()
                ranks: dict[bytes, int] = {}
                for token, token_id in vocab.items():
                    raw = bytearray()
                    for ch in str(token):
                        byte = decoder.get(ch)
                        if byte is None:
                            raise ValueError("tokenizer asset 含未知 byte-level 字符")
                        raw.append(byte)
                    ranks[bytes(raw)] = int(token_id)
                special_tokens = {
                    str(item.get("content")): int(item.get("id"))
                    for item in data.get("added_tokens") or []
                    if isinstance(item, dict)
                    and item.get("content")
                    and isinstance(item.get("id"), int)
                }
                self._encoding = tiktoken.Encoding(
                    name="novelai-v5-full-qwen",
                    pat_str=pattern,
                    mergeable_ranks=ranks,
                    special_tokens=special_tokens,
                )
            except NAIV5TokenizerUnavailable:
                raise
            except Exception as exc:
                raise NAIV5TokenizerUnavailable(
                    f"NAI V5 tokenizer 加载失败，已停止生图: {type(exc).__name__}"
                ) from exc
        return self._encoding

    def count(self, text: str) -> int:
        """Return the exact V5 Full token count for prompt/negative text."""
        if not isinstance(text, str) or not text:
            return 0
        import unicodedata

        normalized = unicodedata.normalize("NFC", text)
        encoding = self._load()
        ids = encoding.encode(normalized, disallowed_special=())
        return len(ids)


_COUNTER: NAIV5TokenCounter | None = None
_COUNTER_LOCK = threading.Lock()


def get_nai_v5_token_counter() -> NAIV5TokenCounter:
    """Return a process-wide lazily loaded V5 token counter."""
    global _COUNTER
    if _COUNTER is None:
        with _COUNTER_LOCK:
            if _COUNTER is None:
                _COUNTER = NAIV5TokenCounter()
    return _COUNTER


__all__ = (
    "NAI_V5_FULL_TOKEN_LIMIT",
    "NAIV5TokenCounter",
    "NAIV5TokenizerUnavailable",
    "get_nai_v5_token_counter",
)
