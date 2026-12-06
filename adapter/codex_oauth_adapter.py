"""Standalone Codex OAuth image generation adapter using OpenAI PKCE credentials."""

from __future__ import annotations

import base64
import binascii
import json
import time
from typing import Any, ClassVar

import aiohttp
from astrbot.api import logger

from ..core.adapters.base import BaseImageAdapter
from ..core.oauth.codex_oauth import (
    CODEX_DEFAULT_BASE_URL,
    KNOWN_GPT_IMAGE_MODELS,
    CodexOAuthCredentials,
    CodexOAuthStore,
    build_codex_backend_headers,
    normalize_auth_profile,
)
from ..core.shared.constants import UNSPECIFIED_OPTION
from ..core.shared.logging import safe_log_error_body
from ..core.shared.types import (
    AdapterConfig,
    GenerationRequest,
    GenerationResult,
    ImageCapability,
)

MAX_SSE_RESPONSE_BYTES = 64 * 1024 * 1024
FALLBACK_CONTROLLER_MODEL = "gpt-5.4"


class CodexOAuthAdapter(BaseImageAdapter):
    """Standalone adapter calling OpenAI Codex Responses image generation via OAuth."""

    DEFAULT_BASE_URL = CODEX_DEFAULT_BASE_URL
    requires_api_key = False
    requires_oauth_store = True

    KNOWN_IMAGE_MODELS: ClassVar[tuple[str, ...]] = KNOWN_GPT_IMAGE_MODELS
    ASPECT_RATIO_SIZE_MAP: ClassVar[dict[str, str]] = {
        "1:1": "1024x1024",
        "3:2": "1536x1024",
        "4:3": "1536x1024",
        "5:4": "1536x1024",
        "16:9": "1536x1024",
        "21:9": "1536x1024",
        "2:3": "1024x1536",
        "3:4": "1024x1536",
        "4:5": "1024x1536",
        "9:16": "1024x1536",
        "1:2": "1024x1536",
    }
    VALID_OUTPUT_FORMATS: ClassVar[frozenset[str]] = frozenset(
        {"", "png", "jpeg", "webp"}
    )

    def __init__(
        self,
        config: AdapterConfig,
        *,
        oauth_store: CodexOAuthStore | None = None,
    ):
        super().__init__(config)
        self.oauth_store = oauth_store

    def get_capabilities(self) -> ImageCapability:
        """Return adapter capabilities from configuration options."""
        return self._get_configured_capabilities()

    def _get_session(self) -> aiohttp.ClientSession:
        """Return an HTTP session honoring container proxy env vars (`trust_env=True`)."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(trust_env=True)
        return self._session

    def _auth_profile(self) -> str:
        return normalize_auth_profile(self.config.extra.get("auth_profile"))

    def _responses_url(self) -> str:
        base = (self.base_url or self.DEFAULT_BASE_URL).strip().rstrip("/")
        if base.endswith("/responses"):
            return base
        return f"{base}/responses"

    def _get_output_format(self) -> str:
        return str(self.config.extra.get("output_format") or "").strip().lower()

    def _map_aspect_ratio_to_size(self, aspect_ratio: str | None) -> str | None:
        ratio = str(aspect_ratio or "").strip()
        if not ratio or ratio == UNSPECIFIED_OPTION:
            return None
        return self.ASPECT_RATIO_SIZE_MAP.get(ratio)

    def _resolve_models(
        self, creds: CodexOAuthCredentials
    ) -> tuple[str, str | None]:
        """Resolve `(controller_model, image_model)` for the Responses payload."""
        selected = (self.model or "").strip()
        controller_override = str(
            self.config.extra.get("controller_model") or ""
        ).strip()
        fallback_controller = (
            controller_override
            or creds.default_controller_model
            or (creds.discovered_models[0] if creds.discovered_models else "")
            or FALLBACK_CONTROLLER_MODEL
        )

        if not selected or selected.lower() == "default":
            return fallback_controller, "gpt-image-2.6-sunburst"
        if selected.lower().startswith("gpt-image-"):
            return fallback_controller, selected
        # User picked a Codex controller model directly; use default GPT Image tool model.
        return selected, "gpt-image-2.6-sunburst"

    def _pre_generate(self, request: GenerationRequest) -> GenerationResult | None:
        """Validate standalone OAuth store and static options before retrying."""
        if request.gif_requested:
            return GenerationResult(
                images=None,
                error="Codex OAuth 后端当前不支持 GIF 动图输出",
            )

        output_format = self._get_output_format()
        if output_format not in self.VALID_OUTPUT_FORMATS:
            return GenerationResult(
                images=None,
                error=f"不支持的输出格式: {output_format}（仅支持留空、png、jpeg 或 webp）",
            )

        if self.oauth_store is None:
            return GenerationResult(
                images=None,
                error="Codex OAuth 凭据管理器未初始化",
            )

        status = self.oauth_store.get_status(self._auth_profile())
        if not status.get("authorized"):
            return GenerationResult(
                images=None,
                error="Codex OAuth 尚未授权，请在通用生图控制台点击「获取授权链接」完成 OpenAI 账号登录",
            )
        return None

    async def _generate_once(
        self, request: GenerationRequest
    ) -> tuple[list[bytes] | None, str | None]:
        """Execute one Codex OAuth Responses image generation call (with 401 refresh retry)."""
        if self.oauth_store is None:
            return None, "Codex OAuth 凭据管理器未初始化"

        profile = self._auth_profile()
        try:
            creds = await self.oauth_store.get_valid_credentials(
                profile,
                proxy=self.proxy,
            )
        except Exception as exc:  # noqa: BLE001
            return None, safe_log_error_body(exc)

        # Lazily discover account controller model once if not explicitly configured.
        if (
            not str(self.config.extra.get("controller_model") or "").strip()
            and not creds.default_controller_model
            and not creds.discovered_models
        ):
            try:
                await self.oauth_store.fetch_models(
                    profile,
                    base_url=self.base_url or self.DEFAULT_BASE_URL,
                    proxy=self.proxy,
                )
                creds = await self.oauth_store.get_valid_credentials(
                    profile,
                    proxy=self.proxy,
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug(
                    f"{self._get_log_prefix(request.task_id)} 自动探测主控模型失败，回退默认模型: "
                    f"{safe_log_error_body(exc, 120)}"
                )

        controller_model, image_model = self._resolve_models(creds)
        payload = self._build_payload(
            request,
            controller_model=controller_model,
            image_model=image_model,
        )
        url = self._responses_url()

        self._log_request_overview(
            request,
            url,
            payload=payload,
            extra={
                "授权档": profile,
                "主控模型": controller_model,
                "图片模型": image_model or "默认",
                "尺寸": self._map_aspect_ratio_to_size(request.aspect_ratio) or "auto",
            },
        )
        self._log_debug_json("请求", payload, request.task_id)

        start_time = time.time()
        status, response_data, error = await self._post_responses(
            url,
            payload,
            creds,
            request,
            start_time,
        )
        if status == 401:
            try:
                creds = await self.oauth_store.get_valid_credentials(
                    profile,
                    proxy=self.proxy,
                    force_refresh=True,
                )
            except Exception as exc:  # noqa: BLE001
                return None, f"OAuth 令牌刷新失败: {safe_log_error_body(exc)}"
            status, response_data, error = await self._post_responses(
                url,
                payload,
                creds,
                request,
                start_time,
            )

        if error:
            return None, error
        if not response_data:
            return None, "Codex OAuth 响应为空"

        images = self._extract_images_from_response(response_data, request.task_id)
        if images:
            return images, None
        return None, "Codex OAuth 响应未包含可提取的图片数据"

    def _build_payload(
        self,
        request: GenerationRequest,
        *,
        controller_model: str,
        image_model: str | None,
    ) -> dict[str, Any]:
        image_parts = [
            {
                "type": "input_image",
                "image_url": f"data:{img.mime_type or 'image/png'};base64,{base64.b64encode(img.data).decode('ascii')}",
            }
            for img in (request.images or [])
        ]
        tool: dict[str, Any] = {
            "type": "image_generation",
            "action": "edit" if image_parts else "generate",
        }
        if size := self._map_aspect_ratio_to_size(request.aspect_ratio):
            tool["size"] = size
        if image_model:
            tool["model"] = image_model
        if output_format := self._get_output_format():
            tool["output_format"] = output_format

        return {
            "model": controller_model,
            "input": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": request.prompt},
                        *image_parts,
                    ],
                }
            ],
            "instructions": request.prompt,
            "tools": [tool],
            "tool_choice": {"type": "image_generation"},
            "stream": True,
            "store": False,
        }

    async def _post_responses(
        self,
        url: str,
        payload: dict[str, Any],
        creds: CodexOAuthCredentials,
        request: GenerationRequest,
        start_time: float,
    ) -> tuple[int, dict[str, Any] | None, str | None]:
        headers = build_codex_backend_headers(
            creds.access_token,
            creds.account_id,
            accept="text/event-stream",
        )
        session = self._get_session()
        try:
            async with session.post(
                url,
                json=payload,
                headers=headers,
                proxy=self.proxy,
                timeout=self._get_timeout(),
            ) as resp:
                duration = time.time() - start_time
                self._log_response_status(request, resp.status, duration)
                if not 200 <= resp.status < 300:
                    error_text = await resp.text()
                    self._log_debug_json_text("响应", error_text, request.task_id)
                    if resp.status != 401:
                        self._log_api_error(
                            request,
                            resp.status,
                            duration,
                            error_text,
                            label="Codex OAuth 错误",
                        )
                    return (
                        resp.status,
                        None,
                        self._format_api_error_message(resp.status, error_text),
                    )

                content_type = (resp.headers.get("Content-Type") or "").lower()
                if "text/event-stream" in content_type:
                    response_data, sse_error = await self._consume_sse_response(
                        resp, request.task_id
                    )
                    return resp.status, response_data, sse_error

                raw_body = await resp.read()
                try:
                    data = json.loads(raw_body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return resp.status, None, "Codex OAuth 响应 JSON 解析失败"
                if not isinstance(data, dict):
                    return resp.status, None, "Codex OAuth 响应必须是 JSON 对象"
                return resp.status, data, self._response_error(data)
        except Exception as exc:  # noqa: BLE001
            duration = time.time() - start_time
            self._log_request_exception(
                request,
                duration,
                exc,
                label=f"Codex OAuth 请求异常 (配置超时 {self.timeout}s)",
            )
            return 0, None, safe_log_error_body(exc)

    async def _consume_sse_response(
        self,
        resp: aiohttp.ClientResponse,
        task_id: str | None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Read an SSE stream safely (supporting multi-MB base64 lines)."""
        buffer = bytearray()
        total_bytes = 0
        completed_response: dict[str, Any] | None = None
        output_items: list[dict[str, Any]] = []
        last_error: str | None = None

        async for chunk in resp.content.iter_any():
            total_bytes += len(chunk)
            if total_bytes > MAX_SSE_RESPONSE_BYTES:
                return None, "Codex OAuth 图像响应体积超出限制"
            buffer.extend(chunk)
            while True:
                newline_idx = buffer.find(b"\n")
                if newline_idx < 0:
                    break
                raw_line = bytes(buffer[:newline_idx])
                del buffer[: newline_idx + 1]
                done, event_resp, event_item, event_err = self._handle_sse_line(
                    raw_line, task_id
                )
                if event_err:
                    last_error = event_err
                if event_item is not None:
                    output_items.append(event_item)
                if event_resp is not None:
                    completed_response = event_resp
                if done:
                    break
            if completed_response is not None or last_error is not None:
                break

        if buffer and completed_response is None and last_error is None:
            _, event_resp, event_item, event_err = self._handle_sse_line(
                bytes(buffer), task_id
            )
            if event_err:
                last_error = event_err
            if event_item is not None:
                output_items.append(event_item)
            if event_resp is not None:
                completed_response = event_resp

        if last_error:
            return None, last_error
        if completed_response is not None:
            if output_items and not completed_response.get("output"):
                completed_response = {**completed_response, "output": output_items}
            if err := self._response_error(completed_response):
                return None, err
            return completed_response, None
        if output_items:
            return {"output": output_items}, None
        return None, "Codex OAuth SSE 流未返回完成事件或图像结果"

    def _handle_sse_line(
        self,
        raw_line: bytes,
        task_id: str | None,
    ) -> tuple[bool, dict[str, Any] | None, dict[str, Any] | None, str | None]:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line or not line.startswith("data:"):
            return False, None, None, None
        data_str = line[5:].strip()
        if not data_str or data_str == "[DONE]":
            return data_str == "[DONE]", None, None, None
        try:
            event = json.loads(data_str)
        except json.JSONDecodeError:
            logger.debug(f"{self._get_log_prefix(task_id)} 忽略无法解析的 SSE 片段")
            return False, None, None, None
        if not isinstance(event, dict):
            return False, None, None, None

        event_type = str(event.get("type") or "").strip().lower()
        if event_type in {"error", "response.error"}:
            err = event.get("error") or event.get("message") or event
            return True, None, None, f"Codex OAuth 返回错误: {safe_log_error_body(err, 200)}"

        if event_type in {"response.failed", "response.incomplete"}:
            resp_obj = event.get("response") if isinstance(event.get("response"), dict) else event
            err_msg = self._response_error(resp_obj) or f"Codex OAuth 请求未完成 ({event_type})"
            return True, None, None, err_msg

        if event_type == "response.completed":
            resp_obj = event.get("response") if isinstance(event.get("response"), dict) else event
            return True, resp_obj, None, None

        if event_type == "response.output_item.done":
            item = event.get("item")
            if isinstance(item, dict) and item.get("type") == "image_generation_call":
                return False, None, item, None

        return False, None, None, None

    def _response_error(self, response_data: dict[str, Any]) -> str | None:
        error = response_data.get("error")
        if error not in (None, "", {}, []):
            return f"Codex OAuth 返回错误: {safe_log_error_body(error, 200)}"
        status = str(response_data.get("status") or "").strip().lower()
        if status in {"failed", "error", "cancelled", "canceled"}:
            return f"Codex OAuth 任务失败: {status}"
        incomplete = response_data.get("incomplete_details")
        if status == "incomplete" or incomplete:
            return f"Codex OAuth 响应不完整: {safe_log_error_body(incomplete or status, 160)}"
        return None

    def _extract_images_from_response(
        self, response_data: dict[str, Any], task_id: str | None
    ) -> list[bytes]:
        output = response_data.get("output")
        if not isinstance(output, list):
            return []

        images: list[bytes] = []
        for item in output:
            if not isinstance(item, dict):
                continue
            item_type = str(item.get("type") or "").strip().lower()
            if item_type == "image_generation_call":
                for field in ("result", "b64_json", "result_b64", "base64"):
                    raw = item.get(field)
                    if isinstance(raw, str) and raw.strip():
                        decoded = self._decode_base64_str(raw, task_id)
                        if decoded:
                            images.append(decoded)
                            break
        return images

    def _decode_base64_str(self, raw: str, task_id: str | None) -> bytes | None:
        candidate = raw.strip()
        if candidate.startswith("data:") and ";base64," in candidate:
            _, _, candidate = candidate.partition(";base64,")
        try:
            return base64.b64decode(candidate)
        except (binascii.Error, ValueError) as exc:
            logger.warning(
                f"{self._get_log_prefix(task_id)} Base64 图片解码失败: "
                f"{safe_log_error_body(exc)}"
            )
            return None
