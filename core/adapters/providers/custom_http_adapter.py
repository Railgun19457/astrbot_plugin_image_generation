from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import json
import re
import time
from dataclasses import replace
from typing import Any

import aiohttp

from ...adapters.base import BaseImageAdapter
from ...adapters.http_transport import (
    MAX_RESPONSE,
    ProtocolError,
    bounded_read,
    download,
    endpoint_url,
    verify_image,
)
from ...adapters.scheduling import Dispatch, Group, retry_after
from ...shared.constants import (
    UNSPECIFIED_OPTION,
)
from ...shared.types import (
    AdapterRequest,
    GenerationResult,
    ImageCapability,
    ImageData,
)
from ..retry import RETRY_KINDS, can_repeat_http, failure_kind, retry_delay
from ..runtime import AttemptRuntime

PLACEHOLDER_PATTERN = re.compile(r"\{([a-zA-Z0-9_]+)\}")
EXACT_PLACEHOLDER_PATTERN = re.compile(r"^\{([a-zA-Z0-9_]+)\}$")


class CustomHTTPAdapter(BaseImageAdapter):
    """User-defined HTTP JSON image generation adapter."""

    requires_api_key = False

    def get_capabilities(self) -> ImageCapability:
        """Return adapter capabilities."""
        return self._get_configured_capabilities()

    def signature(self):
        # Reject stale recovery when the destination, credentials or protocol changed.
        data = [self.base_url, self.model, self.api_keys, self.config.extra]
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    async def _generate_once(self, request) -> GenerationResult:
        return await self.generate(request)

    async def generate(self, request, *, runtime: AttemptRuntime | None = None):
        # Request-local stage options never mutate a pooled adapter.
        worker = copy.copy(self)
        worker.config = replace(self.config, extra=dict(self.config.extra))
        worker.runtime = runtime or AttemptRuntime()
        worker.dispatch = worker.runtime.dispatch or Dispatch(
            Group(), self.config.extra
        )
        worker.request = request
        worker.base_signature = self.signature()
        worker.download_count = 0
        worker.image_bytes = 0
        try:
            worker.context = self._build_placeholder_context(request)
            if self.config.extra.get(
                "request_mode", "sync"
            ) == "sync" and self.config.extra.get("task_timeout"):
                async with asyncio.timeout(self.config.extra["task_timeout"]):
                    return GenerationResult(images=await worker._run())
            return GenerationResult(images=await worker._run())
        except ProtocolError as exc:
            return GenerationResult.terminal(str(exc), "protocol")
        except TimeoutError:
            return GenerationResult(
                error="HTTP 任务超时，远端结果待核实",
                error_code="submission_unknown",
                retryable=False,
                stop_failover=True,
            )
        except (
            aiohttp.ClientError,
            OSError,
            ValueError,
            TypeError,
            LookupError,
            RuntimeError,
            AttributeError,
            OverflowError,
        ):
            # Never log URLs, headers, exception text or a raw provider response.
            return GenerationResult(
                error="HTTP 请求失败或配置错误，未重复提交", stop_failover=True
            )

    def _note(self, stage, **fields):
        job = self.runtime.remote
        for field in ("position", "progress", "eta"):
            job.pop(field, None)
        job.update(
            stage=stage, updated=time.time(), signature=self.base_signature, **fields
        )
        if self.runtime.checkpoint:
            self.runtime.checkpoint()

    def _first(self, data, path):
        values = self._extract_path_values(data, path)
        return values[0] if values else None

    def _object(self, raw, default):
        value = (
            json.loads(raw)
            if isinstance(raw, str) and raw.strip()
            else (default if raw in ("", None) else raw)
        )
        if not isinstance(value, dict):
            raise ProtocolError("HTTP 模板应为 JSON 对象")
        return value

    def _stage(self, name):
        cfg = self.config.extra
        default_method = {"submit": self._request_method(), "cancel": "DELETE"}.get(
            name, "GET"
        )
        data = self._object(cfg.get(name + "_json"), {}).copy()
        if name == "submit":
            data = {
                "endpoint": cfg.get("endpoint", ""),
                "query": self._object(cfg.get("query_params_json"), {}),
                "body": self._object(
                    cfg.get("payload_json"), {"model": "{model}", "prompt": "{prompt}"}
                ),
                "codes": list(self._success_status_codes()),
                "error_path": cfg.get("error_result_path"),
                **data,
            }
            if self.request.images:
                data.update(self._object(cfg.get("edit_json"), {}))
        data.setdefault("method", default_method)
        data.setdefault(
            "headers",
            self._object(
                cfg.get("headers_json"), {"Authorization": "Bearer {api_key}"}
            ),
        )
        return data

    def _build(self, stage):
        method = stage["method"].upper()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            raise ProtocolError("HTTP Method 无效")
        url = endpoint_url(self.base_url, stage.get("endpoint", ""), self.context)
        if any(
            "{" in name
            or name.casefold() in {"host", "transfer-encoding", "content-length"}
            for name in stage["headers"]
        ):
            raise ProtocolError("禁止动态或保留请求头名")
        headers = self._normalize_headers(
            self._render_template_value(stage["headers"], self.context)
        )
        kwargs = {
            "headers": headers,
            "params": self._render_template_value(stage.get("query", {}), self.context),
            "timeout": self._get_timeout(),
            "proxy": self.proxy,
            "allow_redirects": False,
        }
        if method not in {"GET", "DELETE"} or stage.get("send_body"):
            body = self._render_template_value(stage.get("body", {}), self.context)
            if stage.get("multipart_field"):
                form = aiohttp.FormData()
                for key, val in body.items():
                    form.add_field(
                        key, val if isinstance(val, str) else json.dumps(val)
                    )
                for i, img in enumerate(self.request.images):
                    form.add_field(
                        stage["multipart_field"],
                        img.data,
                        filename=f"reference-{i}",
                        content_type=img.mime_type,
                    )
                kwargs["headers"] = {
                    k: v for k, v in headers.items() if k.lower() != "content-type"
                }
                kwargs["data"] = form
            else:
                kwargs["json"] = body
        return method, url, kwargs

    async def _exchange(self, name, stage, lease=None):
        submit = name == "submit"
        for attempt in range(self.max_retry_attempts):
            if self.runtime.retry_status_callback and (submit or attempt):
                self.runtime.retry_status_callback(attempt + 1, self.max_retry_attempts)
            method, url, kwargs = self._build(stage)
            _, delay = retry_delay(self.config.extra, attempt + 1, 1)
            status = None
            try:
                async with self.dispatch.slot(submit=submit):
                    if submit:
                        self.result_base = url
                        if not lease:
                            self._note("sync_submitting", submitted=time.time())
                        if lease:
                            self._note("submitting", submitted=time.time())
                            lease.pending = True
                    async with (
                        aiohttp.ClientSession(
                            cookie_jar=aiohttp.DummyCookieJar()
                        ) as session,
                        session.request(method, url, **kwargs) as response,
                    ):
                        status = response.status
                        if status == 429:
                            if submit:
                                self._note("rate_limited")
                            if lease:
                                lease.pending = False
                            delay = max(
                                delay,
                                retry_after(response.headers.get("Retry-After")),
                            )
                            if submit:
                                group = self.dispatch.group
                                group.next_submit = max(
                                    group.next_submit, time.monotonic() + delay
                                )
                        elif (
                            status in stage.get("codes", [200]) and 200 <= status < 300
                        ):
                            body = await bounded_read(response)
                            if response.content_type.startswith("image/") and name in (
                                "submit",
                                "result",
                            ):
                                return await asyncio.to_thread(
                                    verify_image, body, response.content_type
                                )
                            data = json.loads(body) if body else {}
                            if stage.get("success_path"):
                                actual = self._first(data, stage["success_path"])
                                if actual is None or not any(
                                    type(actual) is type(v) and actual == v
                                    for v in stage.get("success_values", [True])
                                ):
                                    raise ProtocolError(f"{name} 业务条件未满足")
                            error_path = stage.get("error_path")
                            if error_path and self._first(data, error_path):
                                raise ProtocolError(f"{name} 返回业务错误")
                            if (
                                submit
                                and not error_path
                                and self._extract_error_message(data)
                            ):
                                raise ProtocolError("提交返回业务错误")
                            return data
                        elif not can_repeat_http(name, status):
                            if submit and status in (
                                400,
                                401,
                                403,
                                404,
                                405,
                                413,
                                415,
                                422,
                            ):
                                if lease:
                                    lease.pending = False
                                self._note("rejected")
                            raise ProtocolError(f"{name} HTTP {status}")
            except (aiohttp.ClientError, TimeoutError):
                status = None
                if not can_repeat_http(name, None):
                    raise ProtocolError(f"{name} 响应丢失，结果待核实") from None
            # The protocol permits only explicit throttling on submit. User
            # settings may further restrict retries, never broaden them.
            kind = (
                failure_kind(GenerationResult(http_status=status))
                if status
                else "network"
            )
            if (
                attempt + 1 == self.max_retry_attempts
                or name == "cancel"
                or status in self.non_retryable_status_codes
                or kind not in self.config.extra.get("_retry_errors", RETRY_KINDS)
            ):
                raise ProtocolError(f"{name} 请求失败或被限流")
            await asyncio.sleep(delay)

    async def _run(self):
        cfg = self.config.extra
        submit = self._stage("submit")
        for key in ("image_path", "image_type"):
            if key in submit:
                cfg["image_result_" + key[6:]] = submit[key]
        if cfg.get("request_mode", "sync") not in ("sync", "async"):
            raise ProtocolError("请求模式无效")
        if cfg.get("request_mode", "sync") == "sync":
            if self.runtime.remote:
                raise ProtocolError("存在远端记录，已阻止重复提交")
            images = await self._images(await self._exchange("submit", submit))
            self._note("success")
            return images
        poll = self._stage("poll")
        result = self._stage("result")
        cancel = self._stage("cancel")
        if (
            not poll.get("endpoint")
            or not poll.get("status_path")
            or not submit.get("task_id_path")
        ):
            raise ProtocolError("异步模式缺少提交 ID 路径或轮询配置")
        from ...config.http_settings import state_map

        try:
            states = state_map(poll)
        except ValueError as exc:
            raise ProtocolError(str(exc)) from None
        interval = max(0.1, float(poll.get("interval_seconds", 5)))
        job = self.runtime.remote
        if job and (not job.get("id") or job.get("signature") != self.base_signature):
            raise ProtocolError("远端任务待人工核对")
        self.result_base = self._build(submit)[1]
        self.context["task_id"] = job.get("id", "preview")
        for stage in (poll, result, cancel):
            if (
                stage.get("endpoint")
                and self._build(stage)[1].origin() != self.result_base.origin()
            ):
                raise ProtocolError("异步各阶段必须与提交地址同源")
        self.context["task_id"] = self.request.task_id or ""
        remaining = (cfg.get("task_timeout") or 600) - max(
            0, time.time() - job.get("submitted", time.time())
        )
        if remaining <= 0:
            raise ProtocolError("任务等待时间已过期")
        async with asyncio.timeout(remaining):
            async with self.dispatch.group.inflight(
                cfg.get("max_inflight", 0)
            ) as lease:
                try:
                    if not job:
                        data = await self._exchange("submit", submit, lease)
                        remote_id = self._first(data, submit["task_id_path"])
                        if (
                            type(remote_id) not in (str, int)
                            or not re.fullmatch(r"[\w.:/-]{1,256}", str(remote_id))
                            or any(k and k in str(remote_id) for k in self.api_keys)
                        ):
                            raise ProtocolError("未获得有效远端 ID，提交结果待核实")
                        self._note("submitted", id=str(remote_id))
                    lease.pending = True
                    self.context["task_id"] = job["id"]
                    while True:
                        data = await self._exchange("poll", poll)
                        state = states.get(
                            json.dumps(self._first(data, poll["status_path"]))
                        )
                        if not state:
                            raise ProtocolError("未识别的远端任务状态")
                        metrics = {}
                        for field in ("progress", "position", "eta"):
                            if path := poll.get(field + "_path"):
                                value = self._first(data, path)
                                if type(value) in (int, float) and 0 <= value < 1e12:
                                    metrics[field] = value
                        lease.pending = state in ("pending", "running")
                        self._note(state, **metrics)
                        if state == "success":
                            break
                        if not lease.pending:
                            raise ProtocolError("远端任务失败或已取消")
                        await asyncio.sleep(interval)
                except (ProtocolError, TimeoutError, aiohttp.ClientError):
                    if lease.pending:
                        self._note("remote_unknown")
                    raise
                except asyncio.CancelledError:
                    if lease.pending and not (
                        self.runtime.preserving and self.runtime.preserving()
                    ):
                        if (
                            not job.get("id")
                            or cancel.get("enabled") is not True
                            or not cancel.get("endpoint")
                        ):
                            self._note("local_stopped_remote_unknown")
                        else:
                            try:
                                async with asyncio.timeout(8):
                                    await self._exchange("cancel", cancel)
                                confirmed = bool(
                                    cancel.get("success_path")
                                    or cancel.get("confirm_on_http") is True
                                )
                                lease.pending = not confirmed
                                self._note(
                                    "cancelled" if confirmed else "cancel_requested"
                                )
                            except (
                                aiohttp.ClientError,
                                OSError,
                                ValueError,
                                TypeError,
                                LookupError,
                                RuntimeError,
                                AttributeError,
                                OverflowError,
                            ):
                                self._note("cancel_failed")
                    raise
            if result.get("endpoint"):
                data = await self._exchange("result", result)
            if "image_path" in result:
                cfg["image_result_path"] = result["image_path"]
            if "image_type" in result:
                cfg["image_result_type"] = result["image_type"]
            return await self._images(data)

    async def _images(self, data):
        if isinstance(data, bytes):
            return [data]
        images = await self._extract_images(data, self.request.task_id)
        if not images:
            raise ProtocolError("响应中未找到图片数据")
        return images

    def _request_method(self) -> str:
        method = str(self.config.extra.get("request_method") or "POST").strip().upper()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            return "POST"
        return method

    def _success_status_codes(self) -> set[int]:
        raw = self.config.extra.get("success_status_codes", [200])
        if isinstance(raw, int):
            return {raw}
        if isinstance(raw, str):
            raw = re.split(r"[,，\s]+", raw.strip())
        if not isinstance(raw, list):
            return {200}

        result: set[int] = set()
        for item in raw:
            try:
                result.add(int(item))
            except (TypeError, ValueError):
                continue
        return result or {200}

    def _build_placeholder_context(self, request: AdapterRequest) -> dict[str, Any]:
        image_base64 = [self._image_to_base64(image) for image in request.images]
        image_data_urls = [
            f"data:{image.mime_type};base64,{encoded}"
            for image, encoded in zip(request.images, image_base64, strict=False)
        ]
        image_mime_types = [image.mime_type for image in request.images]

        aspect_ratio = self._placeholder_optional(request.aspect_ratio)
        resolution = self._placeholder_optional(request.resolution)
        from ...routing.catalog import image_size

        width, height = (
            map(int, request.native_size.split("x"))
            if request.native_size
            else image_size(aspect_ratio, resolution)
        )
        first_base64 = image_base64[0] if image_base64 else ""
        first_data_url = image_data_urls[0] if image_data_urls else ""
        first_mime_type = image_mime_types[0] if image_mime_types else ""

        from ...routing.catalog import extension_defaults

        row = self.config.extra.get("model_profiles", {}).get(self.model, {})
        return {
            **extension_defaults(row),
            "width": width,
            "height": height,
            "size": f"{width}x{height}",
            "gif_requested": request.gif_requested,
            "prompt": request.prompt,
            "model": self.model or "",
            "api_key": self._get_current_api_key(),
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "task_id": request.task_id or "",
            "batch_index": request.batch_index,
            "batch_count": request.batch_count,
            "requested_count": request.batch_count,
            "image_count": 1,
            "count": 1,
            "reference_image_count": len(request.images),
            "reference_images_count": len(request.images),
            "reference_images": image_data_urls,
            "reference_images_base64": image_base64,
            "reference_images_base64_nullable": image_base64
            if len(image_base64) > 0
            else None,
            "reference_images_data_url": image_data_urls,
            "reference_images_data_url_nullable": image_data_urls
            if len(image_data_urls) > 0
            else None,
            "reference_images_mime_types": image_mime_types,
            "reference_image_0": first_data_url,
            "reference_image_0_base64": first_base64,
            "reference_image_0_data_url": first_data_url,
            "reference_image_0_mime_type": first_mime_type,
        }

    def _placeholder_optional(self, value: str | None) -> str:
        if not value or value == UNSPECIFIED_OPTION:
            return ""
        return value

    def _image_to_base64(self, image: ImageData) -> str:
        return base64.b64encode(image.data).decode("ascii")

    def _render_template_value(self, value: Any, context: dict[str, Any]) -> Any:
        if isinstance(value, dict):
            rendered: dict[str, Any] = {}
            for key, item in value.items():
                if (
                    isinstance(item, str)
                    and (match := EXACT_PLACEHOLDER_PATTERN.match(item))
                    and match.group(1) in context
                    and context[match.group(1)] is None
                ):
                    continue
                rendered[self._render_template_string(str(key), context)] = (
                    self._render_template_value(item, context)
                )
            return rendered
        if isinstance(value, list):
            return [self._render_template_value(item, context) for item in value]
        if isinstance(value, str):
            if match := EXACT_PLACEHOLDER_PATTERN.match(value):
                if match[1] not in context:
                    raise ProtocolError("模板占位符未定义: " + match[1][:40])
                return context[match[1]]
            return self._render_template_string(value, context)
        return value

    def _render_template_string(self, value: str, context: dict[str, Any]) -> str:
        def replace(match: re.Match[str]) -> str:
            if match[1] not in context:
                raise ProtocolError("模板占位符未定义: " + match[1][:40])
            placeholder_value = context[match[1]]
            if isinstance(placeholder_value, (dict, list)):
                return json.dumps(placeholder_value, ensure_ascii=False)
            if placeholder_value is None:
                return ""
            return str(placeholder_value)

        return PLACEHOLDER_PATTERN.sub(replace, value)

    def _normalize_headers(self, headers: dict[str, Any]) -> dict[str, str]:
        normalized: dict[str, str] = {}
        for key, value in headers.items():
            header_name = str(key).strip()
            header_value = "" if value is None else str(value)
            if not header_name:
                continue
            if (
                header_name.lower() == "authorization"
                and header_value.strip().lower() == "bearer"
            ):
                continue
            normalized[header_name] = header_value
        return normalized

    def _extract_error_message(self, response_data: Any) -> str | None:
        configured_path = str(self.config.extra.get("error_result_path") or "").strip()
        paths = [configured_path] if configured_path else ["error.message", "error"]
        for path in paths:
            for value in self._extract_path_values(response_data, path):
                if value in (None, "", [], {}):
                    continue
                if isinstance(value, (dict, list)):
                    return json.dumps(value, ensure_ascii=False)
                return str(value)
        return None

    async def _extract_images(
        self, response_data: Any, task_id: str | None
    ) -> list[bytes] | None:
        images: list[bytes] = []
        result_type = str(self.config.extra.get("image_result_type") or "auto").strip()
        for path in self._image_result_paths():
            for value in self._extract_path_values(response_data, path):
                images.extend(
                    await self._decode_image_value(value, result_type, task_id)
                )
        return images or None

    def _image_result_paths(self) -> list[str]:
        raw = self.config.extra.get("image_result_path") or self.config.extra.get(
            "image_result_paths"
        )
        if isinstance(raw, list):
            paths = [str(item).strip() for item in raw]
        else:
            raw_text = str(raw or "data.*.b64_json")
            paths = [item.strip() for item in re.split(r"[\n,，]+", raw_text)]
        return [path for path in paths if path]

    def _extract_path_values(self, data: Any, path: str) -> list[Any]:
        normalized_path = path.strip()
        if not normalized_path or normalized_path == "$":
            return [data]
        normalized_path = normalized_path.removeprefix("$.")

        values = [data]
        for part in normalized_path.split("."):
            if not part:
                continue
            next_values: list[Any] = []
            for value in values:
                if part == "*":
                    if isinstance(value, dict):
                        next_values.extend(value.values())
                    elif isinstance(value, list):
                        next_values.extend(value)
                    continue
                if isinstance(value, dict) and part in value:
                    next_values.append(value[part])
                elif isinstance(value, list) and part.isdigit():
                    index = int(part)
                    if 0 <= index < len(value):
                        next_values.append(value[index])
            values = next_values
            if not values:
                break
        return values

    async def _decode_image_value(
        self, value: Any, result_type: str, task_id: str | None
    ) -> list[bytes]:
        if value is None:
            return []
        if isinstance(value, bytes):
            return [value]
        if isinstance(value, list):
            images: list[bytes] = []
            for item in value:
                images.extend(
                    await self._decode_image_value(item, result_type, task_id)
                )
            return images
        if isinstance(value, dict):
            return await self._decode_image_dict(value, result_type, task_id)
        if not isinstance(value, str):
            return []

        raw = value.strip()
        if not raw:
            return []
        mime = None
        downloaded = False
        if raw.startswith("data:image/"):
            mime = raw[5:].split(";", 1)[0]
            decoded = self._decode_base64(raw)
        elif (
            raw.startswith(("http://", "https://", "./"))
            or result_type == "url"
            or (raw.startswith("/") and not raw.startswith("/9j"))
        ):
            self.download_count += 1
            if self.download_count > 16:
                raise ProtocolError("返回图片过多")
            headers = self._object(self.config.extra.get("download_headers_json"), {})
            async with self.dispatch.slot():
                downloaded = True
                decoded = await download(
                    raw,
                    self.result_base,
                    self._normalize_headers(
                        self._render_template_value(headers, self.context)
                    ),
                    self._get_download_timeout(),
                )
        elif result_type in ("auto", "base64", "b64_json"):
            decoded = self._decode_base64(raw)
        else:
            return []
        if not decoded:
            return []
        self.image_bytes += len(decoded)
        if self.image_bytes > MAX_RESPONSE:
            raise ProtocolError("图片总量过大")
        return [
            decoded
            if downloaded
            else await asyncio.to_thread(verify_image, decoded, mime)
        ]

    async def _decode_image_dict(
        self, value: dict[str, Any], result_type: str, task_id: str | None
    ) -> list[bytes]:
        candidates: list[Any] = []
        for key in ("b64_json", "base64", "image", "data", "url"):
            if key in value:
                candidates.append(value[key])
        image_url = value.get("image_url")
        if isinstance(image_url, dict):
            candidates.append(image_url.get("url"))
        elif image_url:
            candidates.append(image_url)

        images: list[bytes] = []
        for candidate in candidates:
            images.extend(
                await self._decode_image_value(candidate, result_type, task_id)
            )
        return images

    def _decode_base64(self, value: str) -> bytes | None:
        raw = value.strip()
        if ";base64," in raw:
            raw = raw.partition(";base64,")[2]
        raw = re.sub(r"\s+", "", raw)
        if not raw:
            return None
        padding = "=" * (-len(raw) % 4)
        try:
            return base64.b64decode(raw + padding, validate=True)
        except ValueError:
            return None
