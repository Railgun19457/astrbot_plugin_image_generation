"""Remote model list fetcher for configured or draft image providers."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from ..shared.constants import (
    GEMINI_DEFAULT_BASE_URL,
    GITEE_AI_DEFAULT_BASE_URL,
    OPENAI_DEFAULT_BASE_URL,
    SILICONFLOW_DEFAULT_BASE_URL,
    VOLCENGINE_ARK_DEFAULT_BASE_URL,
)
from ..shared.logging import safe_log_error_body

DEFAULT_FETCH_TIMEOUT = 25

DEFAULT_BASE_URLS: dict[str, str] = {
    "gemini": GEMINI_DEFAULT_BASE_URL,
    "openai": OPENAI_DEFAULT_BASE_URL,
    "openai_chat": OPENAI_DEFAULT_BASE_URL,
    "siliconflow": SILICONFLOW_DEFAULT_BASE_URL,
    "volcengine_ark": VOLCENGINE_ARK_DEFAULT_BASE_URL,
    "gitee_ai": GITEE_AI_DEFAULT_BASE_URL,
    "modelscope": "https://api-inference.modelscope.cn",
    "agnes_ai": "https://apihub.agnes-ai.com",
    "comfyui": "http://127.0.0.1:8188",
}

IMAGE_MODEL_HINT_RE = re.compile(
    r"(image|img|flux|sdxl|sd3|stable-diffusion|dall-?e|imagen|seedream|kolors|"
    r"qwen-image|z-image|gpt-image|nano-?banana|midjourney|recraft|ideogram|"
    r"wanx|cogview|hidream|bagel|kontext|playground|kandinsky|hunyuan-?dit|"
    r"jimeng|doubao-seedream|grok-2-image|aurora|riverflow|photomaker|dreamshaper)",
    re.IGNORECASE,
)


def _first_api_key(raw_keys: Any) -> str:
    """Return the first non-empty API key from a provider payload."""
    if isinstance(raw_keys, str):
        return raw_keys.strip()
    if isinstance(raw_keys, list):
        for item in raw_keys:
            key = str(item or "").strip()
            if key:
                return key
    return ""


def _strip_v1_suffix(url: str) -> str:
    """Strip trailing `/v1` or endpoint subpaths from a base URL."""
    cleaned = url.strip().rstrip("/")
    if not cleaned:
        return ""
    for marker in ("/v1beta/", "/v1beta", "/v1/", "/v1"):
        if cleaned.endswith(marker):
            cleaned = cleaned[: -len(marker)].rstrip("/")
            break
    return cleaned


def _resolve_base_url(template_key: str, provider: dict[str, Any]) -> str:
    """Resolve the effective base URL for fetching models."""
    raw = str(provider.get("base_url") or "").strip().rstrip("/")
    if raw:
        return raw
    if template_key == "agnes_ai":
        region = str(provider.get("region") or "").strip().lower()
        if region in {"cn", "china"}:
            return "https://api.agnes-ai.cn"
    return DEFAULT_BASE_URLS.get(template_key, "")


def _normalize_model_entry(
    model_id: str,
    *,
    display_name: str = "",
    owned_by: str = "",
    description: str = "",
) -> dict[str, Any] | None:
    """Build one normalized model item for the frontend picker."""
    cleaned_id = str(model_id or "").strip()
    if not cleaned_id:
        return None
    if cleaned_id.startswith("models/"):
        cleaned_id = cleaned_id[len("models/") :].strip()
    if not cleaned_id:
        return None
    return {
        "id": cleaned_id,
        "name": str(display_name or "").strip() or cleaned_id,
        "owned_by": str(owned_by or "").strip(),
        "description": str(description or "").strip()[:160],
        "likely_image": bool(IMAGE_MODEL_HINT_RE.search(cleaned_id)),
    }


def _parse_openai_models_payload(data: Any) -> list[dict[str, Any]]:
    """Parse OpenAI-compatible `/v1/models` responses into normalized items."""
    raw_items: list[Any] = []
    if isinstance(data, dict):
        if isinstance(data.get("data"), list):
            raw_items = data["data"]
        elif isinstance(data.get("models"), list):
            raw_items = data["models"]
    elif isinstance(data, list):
        raw_items = data

    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw_items:
        entry: dict[str, Any] | None = None
        if isinstance(item, str):
            entry = _normalize_model_entry(item)
        elif isinstance(item, dict):
            model_id = str(item.get("id") or item.get("name") or "").strip()
            entry = _normalize_model_entry(
                model_id,
                display_name=str(
                    item.get("displayName") or item.get("display_name") or ""
                ),
                owned_by=str(item.get("owned_by") or item.get("provider") or ""),
                description=str(item.get("description") or ""),
            )
        if entry and entry["id"] not in seen:
            seen.add(entry["id"])
            models.append(entry)
    return models


def _parse_comfyui_object_info(data: Any) -> list[dict[str, Any]]:
    """Extract checkpoint or diffusion model filenames from ComfyUI object_info."""
    if not isinstance(data, dict):
        return []
    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    for node_name, node_meta in data.items():
        if not isinstance(node_meta, dict):
            continue
        required = (node_meta.get("input") or {}).get("required") or {}
        if not isinstance(required, dict):
            continue
        for field_name in ("ckpt_name", "unet_name", "model_name"):
            field_spec = required.get(field_name)
            if not isinstance(field_spec, list) or not field_spec:
                continue
            choices = field_spec[0]
            if not isinstance(choices, list):
                continue
            for choice in choices:
                entry = _normalize_model_entry(
                    str(choice),
                    owned_by=str(node_name),
                )
                if entry and entry["id"] not in seen:
                    entry["likely_image"] = True
                    seen.add(entry["id"])
                    models.append(entry)
    return models


def _build_candidate_requests(
    template_key: str,
    base_url: str,
    api_key: str,
) -> list[tuple[str, dict[str, str], str]]:
    """Build ordered `(url, headers, parser_kind)` attempts for a provider."""
    bearer_headers = {"Accept": "application/json"}
    if api_key:
        bearer_headers["Authorization"] = f"Bearer {api_key}"

    if template_key == "comfyui":
        base = base_url.rstrip("/")
        return [
            (f"{base}/object_info/CheckpointLoaderSimple", bearer_headers, "comfyui"),
            (f"{base}/object_info/UNETLoader", bearer_headers, "comfyui"),
        ]

    if template_key == "gemini":
        base = _strip_v1_suffix(base_url)
        gemini_headers = {"Accept": "application/json"}
        if api_key:
            gemini_headers["x-goog-api-key"] = api_key
        return [
            (f"{base}/v1beta/models?pageSize=200", gemini_headers, "openai"),
            (f"{base}/v1/models", bearer_headers, "openai"),
        ]

    if template_key == "volcengine_ark":
        base = _strip_v1_suffix(base_url)
        attempts: list[tuple[str, dict[str, str], str]] = []
        if base.endswith("/api/v3"):
            attempts.append((f"{base}/models", bearer_headers, "openai"))
        else:
            attempts.append((f"{base}/api/v3/models", bearer_headers, "openai"))
        attempts.append((f"{base}/v1/models", bearer_headers, "openai"))
        return attempts

    if template_key == "codex_responses":
        cleaned = base_url.rstrip("/")
        for suffix in ("/codex/responses", "/responses"):
            if cleaned.endswith(suffix):
                cleaned = cleaned[: -len(suffix)].rstrip("/")
        cleaned = _strip_v1_suffix(cleaned)
        return [(f"{cleaned}/v1/models", bearer_headers, "openai")]

    if template_key == "custom_http":
        parsed = urlsplit(base_url)
        attempts = []
        cleaned = _strip_v1_suffix(base_url)
        if cleaned:
            attempts.append((f"{cleaned}/v1/models", bearer_headers, "openai"))
        if parsed.scheme and parsed.netloc:
            origin = f"{parsed.scheme}://{parsed.netloc}"
            if origin != cleaned:
                attempts.append((f"{origin}/v1/models", bearer_headers, "openai"))
        return attempts

    # Default OpenAI-compatible path (openai, openai_chat, siliconflow, gitee_ai,
    # grok, modelscope, agnes_ai).
    base = _strip_v1_suffix(base_url)
    return [(f"{base}/v1/models", bearer_headers, "openai")]


async def fetch_provider_models(
    provider: dict[str, Any],
    *,
    oauth_store: Any = None,
) -> dict[str, Any]:
    """Fetch remote selectable models for one draft or saved provider config.

    Args:
        provider: Provider dictionary containing `__template_key`, `base_url`,
            `api_keys`, optional `proxy`, and optional `timeout`.
        oauth_store: Optional standalone Codex OAuth credential store.

    Returns:
        A dict with `models`, `source_url`, and `total` on success.

    Raises:
        ValueError: When required connection info is missing or remote fetch fails.
    """
    template_key = str(provider.get("__template_key") or "").strip().lower()
    if not template_key:
        raise ValueError("缺少供应商类型")

    if template_key == "codex_oauth":
        if oauth_store is None:
            raise ValueError("Codex OAuth 凭据管理器未初始化")
        profile = str(provider.get("auth_profile") or "default").strip() or "default"
        base_url = str(provider.get("base_url") or "").strip() or None
        proxy = str(provider.get("proxy") or "").strip() or None
        return await oauth_store.fetch_models(
            profile,
            base_url=base_url,
            proxy=proxy,
        )

    base_url = _resolve_base_url(template_key, provider)
    if not base_url:
        raise ValueError("请先填写接口地址（base_url）后再拉取模型")

    api_key = _first_api_key(provider.get("api_keys"))
    proxy = str(provider.get("proxy") or "").strip() or None
    try:
        raw_timeout = int(provider.get("timeout") or DEFAULT_FETCH_TIMEOUT)
    except (TypeError, ValueError):
        raw_timeout = DEFAULT_FETCH_TIMEOUT
    timeout_sec = max(
        5, min(raw_timeout if raw_timeout > 0 else DEFAULT_FETCH_TIMEOUT, 30)
    )

    attempts = _build_candidate_requests(template_key, base_url, api_key)
    if not attempts:
        raise ValueError("当前供应商类型暂不支持自动拉取模型列表，请手动填写")

    last_error = "无法拉取远程模型列表"
    timeout = aiohttp.ClientTimeout(total=timeout_sec)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        if template_key == "comfyui":
            # Combine checkpoints + UNET models when available.
            merged: list[dict[str, Any]] = []
            seen: set[str] = set()
            source_url = attempts[0][0]
            for url, headers, _ in attempts:
                try:
                    async with session.get(url, headers=headers, proxy=proxy) as resp:
                        if resp.status != 200:
                            last_error = f"HTTP {resp.status}"
                            continue
                        payload = await resp.json(content_type=None)
                        for entry in _parse_comfyui_object_info(payload):
                            if entry["id"] not in seen:
                                seen.add(entry["id"])
                                merged.append(entry)
                except Exception as exc:  # noqa: BLE001
                    last_error = safe_log_error_body(exc, 160)
            if merged:
                merged.sort(key=lambda item: item["id"].lower())
                return {
                    "models": merged,
                    "total": len(merged),
                    "source_url": source_url,
                }
            raise ValueError(f"拉取 ComfyUI 模型失败: {last_error}")

        for url, headers, parser_kind in attempts:
            try:
                async with session.get(url, headers=headers, proxy=proxy) as resp:
                    if resp.status != 200:
                        body = await resp.text()
                        detail = safe_log_error_body(body, 180)
                        last_error = (
                            f"HTTP {resp.status}: {detail}"
                            if detail
                            else f"HTTP {resp.status}"
                        )
                        continue
                    payload = await resp.json(content_type=None)
            except Exception as exc:  # noqa: BLE001
                last_error = safe_log_error_body(exc, 180)
                continue

            models = (
                _parse_openai_models_payload(payload)
                if parser_kind == "openai"
                else _parse_comfyui_object_info(payload)
            )
            if models:
                models.sort(
                    key=lambda item: (
                        0 if item["likely_image"] else 1,
                        item["id"].lower(),
                    )
                )
                return {
                    "models": models,
                    "total": len(models),
                    "source_url": url,
                }
            last_error = "远程接口返回成功，但未解析到任何模型"

    raise ValueError(f"拉取模型列表失败: {last_error}")
