"""Project channel constraints into dashboard controls for each model selector."""

import math

from .auto.validation import PREFIX
from .policy import automatic_route


def merge_parameters(schemas, *, shared=False):
    """Intersect logical defaults. Requests keep alternatives for exact validation."""
    result = {}
    for key in dict.fromkeys(k for schema in schemas for k in schema):
        rows = [schema[key] for schema in schemas if key in schema]
        if shared and len(rows) != len(schemas):
            continue
        field = rows[0].copy()
        if len(rows) > 1:
            kinds = {row["type"] for row in rows}
            if kinds <= {"int", "float"}:
                field["type"] = (
                    ("int" if shared else "float") if len(kinds) > 1 else field["type"]
                )
                field.pop("slider", None)
                for bound, combine in (
                    ("min", max if shared else min),
                    ("max", min if shared else max),
                ):
                    values = [r[bound] for r in rows if bound in r]
                    if values and (shared or len(values) == len(rows)):
                        field[bound] = combine(values)
                    else:
                        field.pop(bound, None)
                if field["type"] == "int":
                    if "min" in field:
                        field["min"] = math.ceil(field["min"])
                    if "max" in field:
                        field["max"] = math.floor(field["max"])
                if field.get("min", float("-inf")) > field.get("max", float("inf")):
                    continue
            elif len(kinds) > 1:
                continue
            lists = [r for r in rows if "options" in r]
            field.pop("labels", None)
            if lists and (shared or len(lists) == len(rows)):
                labels = {
                    v: r.get("labels", r["options"])[i]
                    for r in lists
                    for i, v in enumerate(r["options"])
                }
                options = [
                    v
                    for v in labels
                    if not shared or all(v in r["options"] for r in lists)
                ]
                if not options:
                    continue
                field.update(options=options, labels=[labels[v] for v in options])
            else:
                field.pop("options", None)
            for prop in ("step", "default"):
                if any(r.get(prop) != field.get(prop) for r in rows):
                    field.pop(prop, None)
        result[key] = field
    return result


def request_options(manager):
    catalog = manager.catalog
    choices = {}
    groups = {}
    for key, row in catalog.items():
        if not row["enabled"]:
            continue
        choices[key] = [key]
        groups.setdefault(row["logical_id"].casefold(), []).append(key)
    for name in manager.logical_models:
        choices.setdefault(name, groups[name.casefold()])
    for name, route in manager.route_options.items():
        choices[name] = route["channels"]
    if manager.routes:
        choices["auto"] = choices.get(PREFIX + automatic_route(manager), [])
    result = {}
    for key, candidates in choices.items():
        channels = [k for k in candidates if not catalog[k].get("_unavailable")]
        rows = [catalog[k] for k in channels]
        schemas = [
            {
                k: v
                for k, v in row["parameter_schema"].items()
                if v.get("allow_override")
            }
            for row in rows
        ]
        options = {
            flag: any(row[flag] for row in rows)
            for flag in (
                "negative_prompt",
                "edit",
                "gif",
                "native",
                "supports_ratio",
                "supports_resolution",
            )
        }
        options.update(
            channels=channels,
            parameters=merge_parameters(schemas),
            supports_image_to_image=any(r["references"] != "none" for r in rows),
        )
        if len(rows) == 1:
            options.update(
                max_refs=rows[0]["max_refs"],
                limits=vars(rows[0]["_definition"].sizes).copy(),
            )
        result[key] = options
    return result
