"""Dry-run only: no generator, remote discovery, quota or network calls."""

from .auto.engine import evaluate
from .auto.validation import validate_graph
from .catalog import fallback_plan, switch_reason
from .policy import switch_failures
from .requirements import RequestRequirements
from .size import normalize_size


def preview(catalog, query, routing, settings):
    graph = routing["routes"][query["route"]]
    validate_graph(graph, catalog)
    if not query.get("pixels"):
        for key in ("ratio", "resolution"):
            query["requested_" + key] = query.get(key)
            if query.get(key) in ("不指定", "", None):
                query[key] = query.get("default_" + key, "")
    else:
        query["pixels"] = normalize_size(
            query["pixels"], query.get("ratio"), query.get("resolution")
        )
        query["ratio"] = query["resolution"] = ""
    requirements = RequestRequirements(
        references=int(query.get("references", 0)),
        gif=query.get("gif", False),
        ratio=query.get("ratio", ""),
        resolution=query.get("resolution", ""),
        edit=query.get("edit", False),
        pixels=query.get("pixels", ""),
        negative_prompt=query.get("negative_prompt"),
        parameters=query.get("parameters", {}),
        llm=query.get("llm", False),
    )
    result = evaluate(graph, catalog, requirements, query)
    key = result["model"]
    plan = fallback_plan(catalog, key, settings) if key else []
    result["alternatives"] = []
    attempted_groups = []
    source_policy = catalog.get(key, {}).get("policy", {})
    for k, reason in plan:
        group = catalog[k]["logical_id"].casefold()
        reason = switch_reason(reason, group, attempted_groups, settings)
        if (
            not source_policy.get(reason, True)
            or not reason
            or not switch_failures(settings, reason)
        ):
            continue
        if catalog[k].get("_unavailable") or requirements.incompatible(catalog[k]):
            continue
        source_policy = catalog[k]["policy"]
        attempted_groups.append(group)
        result["alternatives"].append(k)
    if settings.max_attempts:
        result["alternatives"] = result["alternatives"][
            : max(0, settings.max_attempts - 1)
        ]
    return result
