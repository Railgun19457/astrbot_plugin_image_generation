"""Dry-run only: no generator, remote discovery, quota or network calls."""

from .auto.engine import evaluate
from .auto.validation import validate_graph, PREFIX
from .catalog import route_keys


def preview(catalog, query, routing):
    graph = routing["routes"][query["route"]]
    validate_graph(graph, catalog)
    order = routing.get("model_order", [])
    result = evaluate(graph, catalog, query, order)
    key = result["model"]
    plan = []
    if key:
        if routing.get("enable_cross_channel_retry"):
            plan.extend(route_keys(catalog, catalog[key]["logical_id"], order))
        if routing.get("enable_fallback_models"):
            for choice in routing.get("model_fallbacks", {}).get(key) or routing.get(
                "fallback_models", []
            ):
                keys = route_keys(catalog, choice, order)
                plan.extend(
                    keys if routing.get("enable_cross_channel_retry") else keys[:1]
                )
    from .catalog import incompatible

    result["alternatives"] = [
        k
        for k in dict.fromkeys(plan)
        if k != key
        and not catalog[k].get("_unavailable")
        and not incompatible(
            catalog[k],
            int(query.get("references", 0)),
            query.get("gif", False),
            query.get("ratio", ""),
            query.get("resolution", ""),
            edit=query.get("edit", False),
            pixels=query.get("pixels", ""),
        )
    ]
    if routing.get("max_attempts"):
        result["alternatives"] = result["alternatives"][
            : max(0, int(routing["max_attempts"]) - 1)
        ]
    return result


def validate_bindings(cfg, routes, sessions):
    keys = [cfg["generation"].get("model"), *sessions.values()]
    for group in ("personas", "preset_templates"):
        keys.extend(r.get("model") for r in cfg["prompt_templates"].get(group, []))
    keys.extend(r.get("parameters", {}).get("model") for r in cfg.get("shortcuts", []))
    for k in keys:
        if str(k).startswith(PREFIX) and k[len(PREFIX) :] not in routes:
            raise ValueError(f"自动路由不存在：{k}")
    routing = cfg["model_routing"]
    chains = routing.get("model_fallbacks", {})
    for k in [
        *routing.get("fallback_models", []),
        *chains,
        *(v for row in chains.values() for v in row),
    ]:
        if k.startswith(PREFIX):
            raise ValueError("自动路由不能用作回退模型")


def check_removed(removed, cfg, routing, sessions):
    conflicts = []

    def check(key, label):
        if str(key or "").casefold() in removed:
            conflicts.append(f"{key}（{label}）")

    check(cfg["generation"].get("model"), "全局默认")
    for key in sessions.values():
        check(key, "会话绑定")
    for group in ("personas", "preset_templates"):
        for row in cfg["prompt_templates"].get(group, []):
            if isinstance(row, dict):
                check(
                    row.get("model"),
                    row.get("preset_name") or row.get("persona_name") or "模板",
                )
    for command in cfg.get("shortcuts", []):
        check(command.get("parameters", {}).get("model"), "快捷指令")
    for key in routing.fallback_models:
        check(key, "全局回退")
    for source, targets in routing.model_fallbacks.items():
        for key in [source, *targets]:
            check(key, "专属回退")
    if conflicts:
        raise ValueError("请先解除模型引用：" + "、".join(sorted(set(conflicts))))
