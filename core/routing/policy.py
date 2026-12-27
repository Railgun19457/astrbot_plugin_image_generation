"""Select a route once. Never bypass adapter stop_failover or change explicit pixels."""

from ..shared.types import ImageCapability
from ..tasks.models import GenerationTaskCreationError
from .catalog import AUTO, rank_models


def automatic(manager, choice):
    auto = str(choice or "").strip().casefold() in AUTO
    if auto and not manager.auto_route:
        raise GenerationTaskCreationError("model_not_found", "自动选择模型未启用")
    return auto


def select_auto(
    plugin, scope, prompt, count, gif, ratio, resolution, *, edit=False, pixels=""
):
    manager = plugin.config_manager
    current, _ = plugin.router.resolve_session_model(scope)
    ranked = rank_models(
        manager.catalog,
        prompt,
        current,
        count,
        gif,
        ratio,
        resolution,
        prefer_session=manager.prefer_session,
        strategy=manager.route_strategy,
        edit=edit,
        pixels=pixels,
    )
    for index, key in enumerate(ranked):
        try:
            generator, model = plugin.router.prepare_generation_model(
                scope, requested_model=key
            )
        except GenerationTaskCreationError:
            continue
        if (
            count
            and not generator.adapter.get_capabilities()
            & ImageCapability.IMAGE_TO_IMAGE
        ):
            continue
        return model, tuple(ranked[index + 1 :])
    raise GenerationTaskCreationError(
        "model_not_found", "没有满足能力要求的可用自动路由模型"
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
    if scope == "configured":
        return configured
    candidates = [row for row in configured if row[1] == "cross_channel"]
    candidates = [row for row in candidates if manager.catalog[row[0]]["selectable"]]
    if (
        scope == "same_model"
        or not manager.model_routing_settings.enable_fallback_models
    ):
        return candidates
    seen = {key, *[row[0] for row in candidates]}
    for candidate in record.auto_candidates:
        profile = manager.catalog.get(candidate)
        if (
            candidate in seen
            or not profile
            or not profile["auto_select"]
            or not profile["selectable"]
        ):
            continue
        if (
            profile["logical_id"].casefold()
            == manager.catalog[key]["logical_id"].casefold()
            and not manager.model_routing_settings.enable_cross_channel_retry
        ):
            continue
        cfg = manager.resolve_adapter_config(
            candidate, fallback_to_default=False, require_listed_model=True
        )
        if cfg:
            seen.add(candidate)
            candidates.append((candidate, "auto", cfg))
    return candidates


def allows_fallback(result, settings, attempts):
    if settings.max_attempts and attempts >= settings.max_attempts:
        return False
    status = result.http_status if result else None
    if result and (result.stop_failover or status in (400, 422)):
        return False
    if status == 429:
        kind = "limit"
    elif status in (408, 504) or (
        result and result.error_code in ("connect", "timeout")
    ):
        kind = "network"
    elif status and status >= 500:
        kind = "server"
    else:
        kind = "other"
    return kind in settings.failures
