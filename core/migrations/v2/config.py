"""Extract only shared manual settings. Preserve channel-specific differences."""

from ...routing.logical import SHARED_FIELDS


def upgrade(data):
    groups = {}
    for provider in data.get("api_providers", []):
        profiles = provider.get("model_profiles", {})
        for upstream in provider.get("available_models", []):
            row = profiles.get(upstream, {})
            logical = (row.get("logical_id") or upstream).strip()
            groups.setdefault(logical.casefold(), (logical, []))[1].append(row)
    models = data.setdefault("models", {})
    for logical, rows in groups.values():
        common = {}
        for field in sorted(SHARED_FIELDS):
            if field == "aliases":
                aliases = list(
                    dict.fromkeys(a for row in rows for a in row.get(field, []))
                )
                if aliases:
                    common[field] = aliases
            elif field in rows[0] and all(
                field in r and r[field] == rows[0][field] for r in rows
            ):
                common[field] = rows[0][field]
        if common:
            if any(k.casefold() == logical.casefold() for k in models):
                raise ValueError("已有同名逻辑模型，请检查旧配置")
            models[logical] = common
            for row in rows:
                for field in common:
                    row.pop(field, None)
    data["schema_version"] = 2
    return data
