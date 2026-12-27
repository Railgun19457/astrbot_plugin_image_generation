"""Optimistic, per-section saves. Merge concurrent edits to distinct templates."""

from copy import deepcopy


class ConfigConflict(ValueError):
    """The submitted baseline has changed since this editor opened."""


def merge_templates(base, draft, current):
    result = dict(current)
    for key in base.keys() | draft.keys():
        old, new, live = base.get(key), draft.get(key), current.get(key)
        if old == new:
            continue
        if old == live or live == new:
            if key in draft:
                result[key] = new
            else:
                result.pop(key, None)
            continue
        if key not in ("preset_templates", "personas"):
            raise ConfigConflict("模板选项已被修改，请刷新后重试")
        field = "preset_name" if key == "preset_templates" else "persona_name"

        def index(rows, field=field):
            by_name = {row.get(field) or row.get("name"): row for row in rows or []}
            if len(by_name) != len(rows or []) or None in by_name:
                raise ValueError("存在重复模板名，请刷新后重试")
            return by_name

        before, after, latest = map(index, (old, new, live))
        for name in before.keys() | after.keys():
            if before.get(name) != after.get(name) and latest.get(name) not in (
                before.get(name),
                after.get(name),
            ):
                raise ConfigConflict(f"模板 {name} 已被修改，请刷新核对")
        result[key] = [
            latest.get(n, row) if before.get(n) == row else row
            for n, row in after.items()
            if n in latest or before.get(n) != row
        ]
        result[key].extend(
            row for n, row in latest.items() if n not in before and n not in after
        )
    return result


def merge_changes(base, draft, current):
    if not isinstance(base, dict):
        raise ValueError("页面版本过旧，请刷新控制台再保存")
    patch = {}
    for key, value in draft.items():
        if key not in current or key not in base:
            raise ValueError("缺少配置基线，请刷新控制台")
        if value == base[key]:
            continue
        if key == "prompt_templates":
            patch[key] = merge_templates(base[key], value, current[key])
        elif current[key] not in (base[key], value):
            live = current[key]
            changed = []
            if isinstance(live, dict) and isinstance(base[key], dict):
                changed = sorted(
                    k
                    for k in live.keys() | base[key].keys()
                    if live.get(k) != base[key].get(k)
                )
            detail = "（" + "、".join(changed) + "）" if changed else ""
            raise ConfigConflict(f"{key}{detail} 已被其他操作修改，请刷新后重试")
        else:
            patch[key] = value
    return patch


def migrate_bindings(current, patch, renames, sessions):
    """Only move exact, surviving model IDs on an unambiguous provider rename."""
    previous = {p["name"]: p for p in current["api_providers"]}
    providers = {p["name"]: p for p in patch.get("api_providers", [])}
    if (
        not isinstance(renames, dict)
        or not all(isinstance(v, str) for v in renames.values())
        or len(set(renames.values())) != len(renames)
    ):
        raise ValueError("供应商改名映射无效")
    keys = {}
    for old, new in renames.items():
        if (
            old not in previous
            or new not in providers
            or old in providers
            or new in previous
        ):
            raise ValueError("供应商名称复用或已变更，请分次保存")
        for model in previous[old].get("available_models", []):
            if model in providers[new].get("available_models", []):
                keys[f"{old}/{model}".casefold()] = f"{new}/{model}"

    def move(value):
        return keys.get(value.casefold(), value) if isinstance(value, str) else value

    merged = deepcopy({**current, **patch})
    for row in [
        merged["generation"],
        *merged["prompt_templates"].get("preset_templates", []),
        *merged["prompt_templates"].get("personas", []),
    ]:
        if isinstance(row, dict) and "model" in row:
            row["model"] = move(row["model"])
    for command in merged.get("shortcuts", []):
        params = command.get("parameters") or {}
        if isinstance(params, dict) and "model" in params:
            params["model"] = move(params["model"])
    routing = merged["model_routing"]
    for field in ("model_order", "fallback_models"):
        if field in routing:
            routing[field] = list(map(move, routing[field]))
    rules = routing.get("model_fallbacks", {})
    mapped = {move(k): list(map(move, v)) for k, v in rules.items()}
    if len(mapped) != len(rules):
        raise ValueError("改名后专属回退规则冲突")
    routing["model_fallbacks"] = mapped
    return merged, {umo: move(model) for umo, model in sessions.items()}


def rename_logical_bindings(manager, current, patch, renames):
    """Update only logical references after verifying the submitted channel moves."""
    if not isinstance(renames, dict):
        raise ValueError("模型改名映射无效")
    merged = deepcopy({**current, **patch})
    catalog = manager.draft_catalog(merged["api_providers"], merged.get("models", {}))

    def names(config, rows):
        return {v.casefold() for v in config.get("models", {})} | {
            row["logical_id"].casefold() for row in rows.values()
        }

    before = names(current, manager.catalog)
    after = names(merged, catalog)
    exact = {key.casefold() for key in manager.catalog.keys() | catalog.keys()}
    mapping = {}
    for old, new in renames.items():
        if not isinstance(new, str) or not new.strip():
            raise ValueError("逻辑模型新名称无效")
        src, dst = old.casefold(), new.casefold()
        if (
            src not in before
            or dst not in after
            or src in exact
            or dst in exact
            or (src != dst and (src in after or dst in before))
            or dst in {"自动", "auto"}
            or src in mapping
        ):
            raise ValueError("逻辑模型改名冲突，请核对模型和渠道归属")
        mapping[src] = new
    if len(set(v.casefold() for v in mapping.values())) != len(mapping):
        raise ValueError("不能通过改名合并逻辑模型")
    routing = merged["model_routing"]
    for graph in routing.get("routes", {}).values():
        if graph.get("fallback"):
            graph["fallback"] = mapping.get(
                graph["fallback"].casefold(), graph["fallback"]
            )
        for node in graph.get("nodes", []):
            s = node.get("settings", {})
            if s.get("model"):
                s["model"] = mapping.get(s["model"].casefold(), s["model"])
            if "models" in s:
                s["models"] = [mapping.get(k.casefold(), k) for k in s["models"]]
    routing["fallback_models"] = [
        mapping.get(k.casefold(), k) for k in routing.get("fallback_models", [])
    ]
    rules = routing.get("model_fallbacks", {})
    mapped_rules = {
        mapping.get(k.casefold(), k): [mapping.get(t.casefold(), t) for t in v]
        for k, v in rules.items()
    }
    if len(mapped_rules) != len(rules):
        raise ValueError("改名后专属回退规则冲突")
    routing["model_fallbacks"] = mapped_rules
    for row in [
        merged["generation"],
        *merged["prompt_templates"].get("preset_templates", []),
        *merged["prompt_templates"].get("personas", []),
        *(s.get("parameters") or {} for s in merged.get("shortcuts", [])),
    ]:
        key = str(row.get("model") or "").casefold()
        if key in mapping and key not in {"自动", "auto"}:
            row["model"] = mapping[key]
    return merged, mapping


def _normalize_session_models(raw):
    if not isinstance(raw, dict):
        raise ValueError("会话模型绑定格式无效")
    result = {}
    for umo, model in raw.items():
        key = str(umo or "").strip()
        val = str(model or "").strip()
        if key and val:
            result[key] = val
    return result


def save_changes(
    manager,
    store,
    base,
    incoming,
    renames=None,
    model_renames=None,
    session_models=None,
):
    current = manager.export_full_config()
    patch = merge_changes(base, incoming, current) if incoming else {}
    before = store.all()
    sessions = (
        before
        if session_models is None
        else _normalize_session_models(session_models)
    )
    if renames:
        patch, sessions = migrate_bindings(current, patch, renames, sessions)
    if model_renames:
        patch, mapping = rename_logical_bindings(manager, current, patch, model_renames)
        sessions = {
            umo: mapping.get(model.casefold(), model)
            for umo, model in sessions.items()
        }
    if session_models is not None and sessions != before:
        merged = {**current, **patch}
        catalog = manager.draft_catalog(
            merged["api_providers"], merged.get("models", {})
        )
        from ..routing.auto.validation import PREFIX, validate_routes
        from ..routing.preview import validate_bindings

        routes = validate_routes(merged["model_routing"], catalog)
        canonical: dict[str, str] = {}
        for k, p in catalog.items():
            if not p.get("enabled"):
                continue
            canonical[k.casefold()] = k
            canonical.setdefault(p["logical_id"].casefold(), p["logical_id"])
        for r in routes:
            route_key = f"{PREFIX}{r}"
            canonical[route_key.casefold()] = route_key
        normalized_sessions: dict[str, str] = {}
        for umo, model in sessions.items():
            if model == before.get(umo):
                normalized_sessions[umo] = model
                continue
            resolved = canonical.get(model.casefold())
            if not resolved:
                raise ValueError(f"会话 {umo} 绑定的模型不可用：{model}")
            normalized_sessions[umo] = resolved
        sessions = normalized_sessions
        validate_bindings(merged, routes, sessions)
    try:
        if before != sessions:
            store.replace_all(sessions)
        if patch or renames or model_renames:
            manager.save_full_config(patch, sessions=sessions)
    except Exception:
        if before != sessions:
            store.replace_all(before)
        raise
