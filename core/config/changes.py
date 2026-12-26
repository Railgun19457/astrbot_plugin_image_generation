"""Optimistic, per-section saves. Merge concurrent edits to distinct templates."""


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
            raise ValueError("模板选项已被修改，请刷新后重试")
        field = "preset_name" if key == "preset_templates" else "persona_name"

        def index(rows):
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
                raise ValueError(f"模板 {name} 已被修改，请刷新核对")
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
            raise ValueError(f"{key} 已被其他操作修改，请刷新后重试")
        else:
            patch[key] = value
    return patch
