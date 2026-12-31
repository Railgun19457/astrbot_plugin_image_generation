"""Pure route evaluation shared by generation and draft previews."""

import random

from ...shared.constants import UNSPECIFIED_OPTION
from ..catalog import incompatible, route_keys
from .validation import BOOL, NUM


def match(t, s, b, q):
    if t in NUM:
        n = int(q.get(t, 1 if t == "count" else 0))
        v = b["value"]
        return {
            "eq": n == v,
            "gt": n > v,
            "lt": n < v,
            "gte": n >= v,
            "lte": n <= v,
            "range": v <= n <= b.get("max", v),
        }[b["op"]]

    def norm(v):
        v = str(v).strip()
        if t == "pixels":
            v = v.replace("×", "x").replace("*", "x").replace("X", "x")
        return v.casefold() if s.get("ignore_case", True) else v

    values = [norm(x) for x in b["values"]]
    if t == "keyword":
        text = norm(q.get("merged" if s.get("merged") else "prompt", ""))
        hits = [v in text for v in values]
    else:
        actual = q.get("requested_" + t, q.get(t)) or UNSPECIFIED_OPTION
        entries = (
            {norm(v) for v in actual}
            if isinstance(actual, (list, tuple))
            else {norm(actual)}
        )
        hits = [v in entries for v in values]
    return {"any": any(hits), "all": all(hits), "none": not any(hits)}[
        b.get("mode", "any")
    ]


def evaluate(route, catalog, q):
    nodes = {n["id"]: n for n in route["nodes"]}
    dest = {(e["source"], e["port"]): e["target"] for e in route["edges"]}
    key = next(k for k, n in nodes.items() if n["type"] == "start")
    trace = []
    skipped = []
    refs = int(q.get("references", 0))
    if refs < 0:
        raise ValueError("参考图数量不能为负")

    def first(models):
        for name in models:
            for k in route_keys(catalog, name):
                p = catalog[k]
                reason = incompatible(
                    p,
                    refs,
                    q.get("gif", False),
                    q.get("ratio", ""),
                    q.get("resolution", ""),
                    edit=q.get("edit", False),
                    pixels=q.get("pixels", ""),
                    negative_prompt=q.get("negative_prompt"),
                    parameters=q.get("parameters", {}),
                    llm=q.get("llm", False),
                )
                if not reason:
                    reason = p.get("_unavailable", "")
                if not reason:
                    return k
                skipped.append({"model": k, "reason": reason})
        return ""

    result = {"trace": trace, "skipped": skipped, "model": "", "error": ""}
    for _ in range(len(nodes)):
        if not key:
            break
        n = nodes[key]
        t = n["type"]
        s = n.get("settings", {})
        step = {"id": key, "type": t}
        trace.append(step)
        if t == "reject":
            result["error"] = s.get("message") or "该请求被路由规则拒绝"
            return result
        if t == "model":
            result["model"] = first(s["models"])
            if result["model"]:
                return result
            break
        if t == "start":
            port = "next"
        elif t in BOOL:
            yes = (
                refs > 0
                if t == "has_refs"
                else first([s["model"]])
                if t == "available"
                else q.get(t)
            )
            port = "yes" if yes else "no"
        elif t == "weight":
            rows = s["branches"]
            weights = [b["weight"] for b in rows]
            b = random.choices(rows, weights=weights)[0]
            port = b["id"]
            step["probability"] = b["weight"] / sum(weights)
        else:
            port = next((b["id"] for b in s["branches"] if match(t, s, b, q)), "other")
        step["port"] = port
        key = dest.get((key, port))
    result["fallback"] = True
    if route.get("fallback"):
        result["model"] = first([route["fallback"]])
    if not result["model"]:
        result["error"] = "自动路由未找到可用模型，请检查分支、模型能力及兜底设置"
    return result
