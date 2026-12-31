"""Select a route once. Never bypass adapter stop_failover or change explicit pixels."""

from ..tasks.models import GenerationTaskCreationError
from .auto.engine import evaluate
from .auto.validation import PREFIX
from .catalog import AUTO


def automatic_route(manager):
    if manager.default_choice.startswith(PREFIX):
        return manager.default_choice[len(PREFIX) :]
    return next(iter(manager.routes), "")


def route_id(manager, choice):
    if choice.casefold() in AUTO:
        key = automatic_route(manager)
    elif choice.startswith(PREFIX):
        key = choice[len(PREFIX) :]
    else:
        return ""
    if key not in manager.routes:
        raise GenerationTaskCreationError(
            "model_not_found", f"自动路由不可用：{choice}"
        )
    return key


def select_auto(manager, key, requirements, context):
    result = evaluate(
        manager.routes[key],
        manager.catalog,
        requirements,
        context,
    )
    if result["error"]:
        raise GenerationTaskCreationError("rejected", result["error"])
    return result["model"], tuple(
        step["id"] + "/" + step.get("port", "") for step in result["trace"]
    )


def scope_for(manager, source, pixels, choice):
    if source == "auto":
        return "auto"
    if source in {"explicit", "template"}:
        return "pinned" if choice in manager.catalog else "same_model"
    return "pinned" if pixels else "configured"


def failover(manager, key, record):
    if record and record.model_locked:
        return []
    scope = record.route_scope if record else "configured"
    if scope not in ("configured", "same_model", "auto"):
        return []
    configured = manager.resolve_failover_candidates(key)
    if scope == "same_model":
        return [row for row in configured if row[1] == "cross_channel"]
    return configured


def switch_failures(settings, reason):
    if reason == "fallback" and settings.model_failures is not None:
        return settings.model_failures
    return settings.failures


def allows_fallback(result, settings, attempts, reason="cross_channel"):
    if result and (
        result.stop_failover
        or result.retryable is False
        and result.error_code
        in {"validation", "submission_unknown", "accepted", "partial", "authentication"}
    ):
        return False
    if settings.max_attempts and attempts >= settings.max_attempts:
        return False
    from ..adapters.retry import failure_kind

    return failure_kind(result) in switch_failures(settings, reason)
