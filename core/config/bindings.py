"""Canonical names and reference checks for persisted model selections."""

from ..routing.auto.validation import PREFIX
from ..routing.catalog import AUTO, route_keys


def resolve_binding(catalog, routes, value, *, allow_route=True):
    if not isinstance(value, str) or not value:
        return None
    if value.startswith(PREFIX):
        return value if allow_route and value[len(PREFIX) :] in routes else None
    if value.casefold() in AUTO:
        return value if allow_route and routes else None
    keys = route_keys(catalog, value)
    if not keys:
        return None
    key = keys[0]
    return key if key.casefold() == value.casefold() else catalog[key]["logical_id"]


def references(cfg, sessions):
    yield "全局默认", cfg["routing"].get("default_model"), True
    for umo, model in sessions.items():
        yield f"会话 {umo}", model, True
    for group in ("personas", "preset_templates"):
        for row in cfg["prompt_templates"].get(group, []):
            yield f"模板 {row.get('name', '')}", row.get("model"), True
    for cmd in cfg.get("shortcuts", []):
        yield (
            f"快捷指令 {cmd.get('aliases', [])}",
            (cmd.get("parameters") or {}).get("model"),
            True,
        )
    fallback = cfg["failover"].get("cross_model", {})
    for key in fallback.get("defaults", []):
        yield "全局回退", key, False
    for src, targets in fallback.get("overrides", {}).items():
        for key in (src, *targets):
            yield f"专属回退 {src}", key, False


def invalid_bindings(cfg, sessions, catalog, routes):
    # Previously stale bindings must not block unrelated edits or their own repair.
    return {
        (label, str(value))
        for label, value, allow_route in references(cfg, sessions)
        if value not in (None, "")
        and not resolve_binding(catalog, routes, value, allow_route=allow_route)
    }
