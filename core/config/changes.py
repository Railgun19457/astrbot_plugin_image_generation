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
                keys[f"{old}/{model}"] = f"{new}/{model}"

    def move(value):
        return keys.get(value, value)

    merged = deepcopy({**current, **patch})
    for row in [
        merged["generation"],
        *merged["prompt_templates"].get("preset_templates", []),
        *merged["prompt_templates"].get("personas", []),
    ]:
        if isinstance(row, dict) and "model" in row:
            row["model"] = move(row["model"])
    for command in merged.get("shortcuts", []):
        params = command.get("parameters", {})
        if "model" in params:
            params["model"] = move(params["model"])
    routing = merged["model_routing"]
    for field in ("model_order", "fallback_models"):
        if field in routing:
            routing[field] = list(map(move, routing[field]))
    rules = routing.get("model_fallbacks", [])
    if isinstance(rules, dict):
        mapped = {move(k): list(map(move, v)) for k, v in rules.items()}
        if len(mapped) != len(rules):
            raise ValueError("改名后专属回退规则冲突")
        routing["model_fallbacks"] = mapped
    else:
        for i, rule in enumerate(rules):
            if isinstance(rule, str) and "=>" in rule:
                source, targets = rule.split("=>", 1)
                rules[i] = (
                    move(source.strip())
                    + " => "
                    + ", ".join(move(target.strip()) for target in targets.split(","))
                )
    return merged, {umo: move(model) for umo, model in sessions.items()}


def save_changes(manager, store, base, incoming, renames=None):
    current = manager.export_full_config()
    patch = merge_changes(base, incoming, current)
    before = sessions = store.all()
    if renames:
        patch, sessions = migrate_bindings(current, patch, renames, before)
    try:
        if before != sessions:
            store.replace_all(sessions)
        manager.save_full_config(patch, sessions=sessions)
    except Exception:
        if before != sessions:
            store.replace_all(before)
        raise
