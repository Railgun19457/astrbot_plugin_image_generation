"""Shared single-submit transport. Providers own URLs, headers, payloads and decoding."""

import time

from ..shared.logging import safe_log_error_body
from ..shared.types import AdapterRequest, GenerationResult
from .base import BaseImageAdapter
from .retry import transport_failure


async def post_images(
    adapter: BaseImageAdapter,
    request: AdapterRequest,
    url: str,
    headers: dict,
    **kwargs,
) -> GenerationResult:
    start = time.monotonic()
    accepted = False
    try:
        async with adapter._get_session().post(
            url,
            headers=headers,
            proxy=adapter.proxy,
            timeout=adapter._get_timeout(),
            **kwargs,
        ) as response:
            duration = time.monotonic() - start
            status = response.status
            adapter._log_response_status(request, status, duration)
            if status != 200:
                text = await response.text()
                adapter._log_debug_json_text("响应", text, request.task_id)
                adapter._log_api_error(request, status, duration, text)
                return GenerationResult(
                    error=adapter._format_api_error_message(status, text),
                    http_status=status,
                )
            accepted = True
            data = await adapter._read_response_json(response, request.task_id)
            result = await adapter._extract_images(data, request.task_id)
            if not result.images:
                return GenerationResult.terminal(result.error or "响应中未找到图片数据")
            return result
    except Exception as exc:
        adapter._log_request_exception(request, time.monotonic() - start, exc)
        detail = safe_log_error_body(exc) or type(exc).__name__
        return (
            GenerationResult.terminal(detail)
            if accepted
            else transport_failure(exc, detail)
        )
