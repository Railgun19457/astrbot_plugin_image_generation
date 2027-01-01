"""Optimistic, per-section saves. Merge concurrent edits to distinct templates."""

from copy import copy, deepcopy

from .bindings import resolve_binding
from .session_models import SessionModelStore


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

        def index(rows):
            by_name = {row.get("name"): row for row in rows or []}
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
    previous = {p["name"]: p for p in current["providers"]}
    providers = {p["name"]: p for p in patch.get("providers", [])}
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
        if previous[old]["id"] != providers[new]["id"]:
            raise ValueError("改名不能更换供应商 ID")
        for model in (m["id"] for m in previous[old]["models"]):
            if any(m["id"] == model for m in providers[new]["models"]):
                keys[f"{old}/{model}".casefold()] = f"{new}/{model}"

    merged = deepcopy({**current, **patch})
    remap_references(merged, keys)
    return (
        merged,
        keys,
        {umo: keys.get(model.casefold(), model) for umo, model in sessions.items()},
    )


def remap_references(config, mapping):
    """Update all persisted model references for either kind of rename."""

    def move(value):
        return mapping.get(value.casefold(), value) if isinstance(value, str) else value

    routing = config["routing"]
    routing["default_model"] = move(routing.get("default_model", ""))
    for graph in routing.get("routes", {}).values():
        if graph.get("fallback"):
            graph["fallback"] = move(graph["fallback"])
        for node in graph.get("nodes", []):
            settings = node.get("settings", {})
            if settings.get("model"):
                settings["model"] = move(settings["model"])
            if "models" in settings:
                settings["models"] = list(map(move, settings["models"]))
    fallback = config["failover"]["cross_model"]
    fallback["defaults"] = list(map(move, fallback["defaults"]))
    rules = fallback["overrides"]
    mapped = {move(k): list(map(move, v)) for k, v in rules.items()}
    if len(mapped) != len(rules):
        raise ValueError("改名后专属回退规则冲突")
    fallback["overrides"] = mapped
    for row in [
        *config["prompt_templates"].get("preset_templates", []),
        *config["prompt_templates"].get("personas", []),
        *(s.get("parameters") or {} for s in config.get("shortcuts", [])),
    ]:
        if "model" in row:
            row["model"] = move(row["model"])


def rename_logical_bindings(manager, current, patch, renames):
    """Update only logical references after verifying the submitted channel moves."""
    if not isinstance(renames, dict):
        raise ValueError("模型改名映射无效")
    merged = deepcopy({**current, **patch})
    catalog = manager.draft_catalog(merged["providers"], merged.get("models", {}))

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
    if len({v.casefold() for v in mapping.values()}) != len(mapping):
        raise ValueError("不能通过改名合并逻辑模型")
    remap_references(merged, mapping)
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
    *,
    apply=None,
):
    incoming = dict(incoming)
    session_models = incoming.pop("session_models", None)
    current = manager.export_full_config()
    patch = merge_changes(base, incoming, current) if incoming else {}
    before = store.all()
    sessions = dict(before)
    if session_models is not None:
        if not isinstance(base, dict) or "session_models" not in base:
            raise ValueError("缺少会话绑定基线，请刷新控制台")
        original = _normalize_session_models(base["session_models"])
        draft = _normalize_session_models(session_models)
        for umo in original.keys() | draft.keys():
            old, new = original.get(umo), draft.get(umo)
            if old == new:
                continue
            if before.get(umo) not in (old, new):
                raise ConfigConflict("会话绑定已被其他操作修改")
            if new is None:
                sessions.pop(umo, None)
            else:
                sessions[umo] = new
    moved = {}
    if "providers" in patch:
        previous = {p["id"]: p for p in current["providers"]}
        inferred = {
            previous[p["id"]]["name"]: p["name"]
            for p in patch["providers"]
            if p["id"] in previous and previous[p["id"]]["name"] != p["name"]
        }
        if renames and renames != inferred:
            raise ValueError("供应商改名映射与稳定 ID 不一致")
        renames = inferred
    if renames:
        patch, moved, sessions = migrate_bindings(current, patch, renames, sessions)
    if model_renames:
        patch, mapping = rename_logical_bindings(manager, current, patch, model_renames)
        moved.update(mapping)
        sessions = {
            umo: mapping.get(model.casefold(), model) for umo, model in sessions.items()
        }
    candidate = manager.prepare_config(patch, sessions, before) if patch else manager
    for umo, model in sessions.items():
        if before.get(umo) != model:
            resolved = resolve_binding(candidate.catalog, candidate.routes, model)
            if not resolved:
                raise ValueError(f"会话 {umo} 绑定的模型不可用：{model}")
            sessions[umo] = resolved

    if not patch:
        if sessions != before:
            store.replace_all(sessions)
        return moved

    previous = copy(manager)
    previous._page_settings = current
    published = False
    changed_sessions = sessions != before
    journal = (
        changed_sessions
        and isinstance(store, SessionModelStore)
        and manager._page_store is not None
    )
    if journal:
        store.begin_update(manager._page_store.file_path)
    try:
        if changed_sessions:
            store.replace_all(sessions)
        manager.publish_config(candidate)
        published = True
        if apply:
            apply()
        if journal:
            store.finish_update()
    except Exception:
        try:
            if published:
                manager.publish_config(previous)
            elif manager._oauth_store:
                manager._oauth_store.prepare_providers(current["providers"])
            if changed_sessions and store.all() != before:
                store.replace_all(before)
            if journal:
                store.finish_update()
            if published and apply:
                apply()
        except Exception as rollback_error:
            raise RuntimeError(
                "配置回滚未完成，请重新加载插件并检查配置与会话绑定"
            ) from rollback_error
        raise
    return moved
