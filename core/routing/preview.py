"""Dry-run only: no generator, remote discovery, quota or network calls."""

from .auto.engine import evaluate
from .auto.validation import validate_graph, PREFIX
from .catalog import fallback_plan, incompatible


def preview(catalog, query, routing, settings):
    graph = routing["routes"][query["route"]]
    validate_graph(graph, catalog)
    order = routing.get("model_order", [])
    if not query.get("pixels"):
        for key in ("ratio", "resolution"):
            query["requested_" + key] = query.get(key)
            if query.get(key) in ("不指定", "", None):
                query[key] = query.get("default_" + key, "")
    else:
        query["ratio"] = query["resolution"] = ""
    result = evaluate(graph, catalog, query, order)
    key = result["model"]
    plan = fallback_plan(catalog, key, settings) if key else []
    result["alternatives"] = [
        k
        for k, _ in plan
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
        if str(k).casefold() in ("自动", "auto") and not routes:
            raise ValueError("自动路由仍有引用，请设置路由或解除绑定")
        if str(k).startswith(PREFIX) and k[len(PREFIX) :] not in routes:
            raise ValueError(f"自动路由不存在：{k}")
    routing = cfg["model_routing"]
    chains = routing.get("model_fallbacks", {})
    for k in [
        *routing.get("fallback_models", []),
        *chains,
        *(v for row in chains.values() for v in row),
    ]:
        folded = str(k).casefold()
        if folded.startswith(PREFIX.casefold()) or folded in ("自动", "auto"):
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
