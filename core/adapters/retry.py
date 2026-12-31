"""Retry decisions are independent of user-facing error messages."""

import re

from ..shared.types import GenerationResult

_STATUS = re.compile(r"API 错误\s*\((\d{3})\)")


RETRY_KINDS = ("limit", "network", "server", "other")
SWITCH_KINDS = (*RETRY_KINDS, "unavailable")


def failure_kind(result):
    if not result:
        return "other"
    status = result.http_status
    if (
        result.stop_failover
        or result.images
        or status in (400, 401, 403, 422)
        or result.error_code
        in (
            "validation",
            "authentication",
            "submission_unknown",
            "partial",
            "content_filter",
            "safety",
        )
    ):
        return "stop"
    if status in (404, 410):
        return "unavailable"
    if status == 429:
        return "limit"
    if status in (408, 504) or result.error_code in ("connect", "timeout"):
        return "network"
    if status and status >= 500:
        return "server"
    return "other"


def classify(result: GenerationResult, blocked_statuses, blocked_keywords):
    if result.images:
        result.retryable = False
        if result.error:
            result.error_code = result.error_code or "partial"
        return result
    message = result.error or "生成失败"
    result.error = message
    if (
        result.http_status is None
        and not result.error_code
        and (match := _STATUS.match(message))
    ):
        result.http_status = int(match[1])
    status = result.http_status
    if status in (408, 504) or result.error_code in ("submission_unknown", "timeout"):
        result.error_code = "submission_unknown"
        result.stop_failover = True
        result.retryable = False
    if status in (401, 403):
        result.error_code = "authentication"
        result.stop_failover = True
    if failure_kind(result) not in RETRY_KINDS:
        result.retryable = False
    if result.retryable is None:
        result.retryable = (
            status not in blocked_statuses
            if status
            else not any(k in message.lower() for k in blocked_keywords)
        )
    if not result.error_code:
        result.error_code = (
            "rate_limited" if status == 429 else "http" if status else "provider"
        )
    return result


def retry_delay(extra, attempt, key_count):
    """Return whether to rotate credentials and how long to wait in seconds."""
    if extra.get("retry_backoff_ms"):
        return True, extra["retry_backoff_ms"] / 1000
    if extra.get("_retry_interval"):
        return True, extra["_retry_interval"] / 1000
    keys = max(1, key_count)
    return True, (min(2 ** min(attempt // keys, 4), 10) if attempt % keys == 0 else 0)


def can_repeat_http(stage, status):
    """A submission can only repeat on explicit throttling. Cancellation is one-shot."""
    return stage != "cancel" and (
        status == 429 or (stage != "submit" and (status is None or status >= 500))
    )


def transport_failure(exc, message):
    import aiohttp

    if isinstance(exc, aiohttp.ClientConnectorError):
        return GenerationResult(error=message, error_code="connect")
    return GenerationResult.terminal(message, "submission_unknown")
