"""Dry-run only: no generator, remote discovery, quota or network calls."""

from .catalog import incompatible, matched_terms, rank_models, route_keys, select_size


def preview(catalog, query, routing):
    count = int(query.get("references", 0))
    if count < 0:
        raise ValueError("参考图数量不能为负")
    current = query.get("current", "")
    current = next(
        iter(route_keys(catalog, current, routing.get("model_order", []))), current
    )
    args = (
        count,
        bool(query.get("gif")),
        query.get("ratio", ""),
        query.get("resolution", ""),
    )
    opts = dict(edit=bool(query.get("edit")), pixels=query.get("pixels", ""))
    ranked = rank_models(
        catalog,
        str(query.get("prompt", "")),
        current,
        *args,
        **opts,
        strategy=routing.get("strategy", "match"),
        prefer_session=routing.get("prefer_session", True),
    )
    rows = []
    for key, p in catalog.items():
        reason = incompatible(p, *args, **opts)
        if not reason and not p["selectable"]:
            reason = "禁止主动选择"
        if not reason and not p["auto_select"]:
            reason = "未加入自动选模"
        rows.append(
            dict(
                model=key,
                logical_id=p["logical_id"],
                reason=reason,
                matches=[]
                if routing.get("strategy") == "priority"
                else matched_terms(p, str(query.get("prompt", ""))),
                priority=p["priority"],
                rank=ranked.index(key) + 1 if key in ranked else 0,
                size="" if reason else select_size(p, args[2], args[3], opts["pixels"]),
            )
        )
    return sorted(rows, key=lambda row: row["rank"] or len(rows) + 1)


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
