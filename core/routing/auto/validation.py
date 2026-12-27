"""Validate saved graphs separately from the hot path."""

import math
import re
from graphlib import TopologicalSorter, CycleError

PREFIX = "@route/"
BOOL = {"has_refs", "gif", "edit", "available"}
NUM = {"references", "count"}
GROUP = {
    "keyword",
    "ratio",
    "resolution",
    "pixels",
    "presets",
    "personas",
    "source",
    "session",
    "user",
    "session_type",
}
KINDS = BOOL | NUM | GROUP | {"start", "weight", "model", "reject"}


def require(ok, reason):
    if not ok:
        raise ValueError("自动路由：" + reason)


def validate_graph(route, catalog):
    valid = {p["logical_id"] for p in catalog.values() if p["enabled"]}

    def model(key):
        require(
            isinstance(key, str) and key in valid and not key.startswith(PREFIX),
            f"模型不可用或不是普通模型：{key}",
        )

    require(
        isinstance(route, dict) and isinstance(route.get("display_name", ""), str),
        "名称无效",
    )
    layout = route.get("layout", {})
    require(
        isinstance(layout, dict)
        and all(
            isinstance(pos, dict)
            and all(
                type(pos.get(k)) in (float, int) and abs(pos[k]) < 1e7
                for k in ("x", "y")
            )
            for pos in layout.values()
        ),
        "节点坐标无效",
    )
    if route.get("fallback"):
        model(route["fallback"])
    nodes = route.get("nodes")
    edges = route.get("edges")
    require(
        isinstance(nodes, list) and 0 < len(nodes) <= 256 and isinstance(edges, list),
        "节点数量应为 1 到 256",
    )
    ports = {}
    starts = []
    for n in nodes:
        require(isinstance(n, dict), "节点格式错误")
        key = n.get("id")
        t = n.get("type")
        s = n.get("settings", {})
        require(
            isinstance(key, str)
            and key
            and re.fullmatch(r"[\w-]{1,80}", key)
            and key != "__proto__"
            and key not in ports
            and isinstance(t, str)
            and t in KINDS
            and isinstance(s, dict),
            "节点重复或无效",
        )
        require(
            all(type(s.get(flag, False)) is bool for flag in ("merged", "ignore_case")),
            "关键词匹配选项无效",
        )
        ports[key] = set()
        if t == "start":
            starts.append(key)
            ports[key].add("next")
        elif t in BOOL:
            ports[key].update(("yes", "no"))
            if t == "available":
                model(s.get("model"))
        elif t == "model":
            require(
                isinstance(s.get("models"), list) and s["models"],
                "请为输出节点选择模型",
            )
            for v in s["models"]:
                model(v)
        elif t == "reject":
            require(isinstance(s.get("message", ""), str), "拒绝提示无效")
        else:
            branches = s.get("branches")
            require(
                isinstance(branches, list) and 0 < len(branches) <= 100,
                "每个判断需要 1 到 100 个分支",
            )
            if t != "weight":
                ports[key].add("other")
            total = 0
            for b in branches:
                require(isinstance(b, dict), "分支格式错误")
                port = b.get("id")
                require(
                    isinstance(port, str) and port and port not in ports[key],
                    "分支 ID 无效或重复",
                )
                ports[key].add(port)
                if t == "weight":
                    v = b.get("weight")
                    require(
                        type(v) in (int, float) and 0 <= v <= 1e9 and math.isfinite(v),
                        "权重无效",
                    )
                    total += v
                elif t in NUM:
                    require(
                        b.get("op") in ("eq", "gt", "lt", "gte", "lte", "range")
                        and type(b.get("value")) is int
                        and b["value"] >= 0,
                        "数量条件无效",
                    )
                    if b["op"] == "range":
                        require(
                            type(b.get("max")) is int and b["max"] >= b["value"],
                            "范围上限无效",
                        )
                else:
                    values = b.get("values")
                    require(
                        isinstance(values, list)
                        and values
                        and all(isinstance(x, str) and x.strip() for x in values),
                        "请填写分支匹配值",
                    )
                    require(
                        b.get("mode", "any") in ("any", "all", "none"), "匹配方式无效"
                    )
            if t == "weight":
                require(total > 0, "总权重必须大于零")
    require(len(starts) == 1, "必须有一个开始节点")
    graph = TopologicalSorter()
    targets = {}
    for e in edges:
        require(
            isinstance(e, dict)
            and all(isinstance(e.get(k), str) for k in ("source", "target", "port")),
            "连线格式错误",
        )
        a, b, p = e["source"], e["target"], e["port"]
        require(
            b in ports
            and b != starts[0]
            and p in ports.get(a, ())
            and (a, p) not in targets,
            "连线重复或端口不存在",
        )
        graph.add(b, a)
        targets[a, p] = b
    try:
        graph.prepare()
    except CycleError as exc:
        raise ValueError("自动路由：不允许循环连线") from exc
    seen = set(starts)
    queue = list(starts)
    while queue:
        a = queue.pop()
        for port in ports[a]:
            target = targets.get((a, port))
            if target and target not in seen:
                queue.append(target)
                seen.add(target)
    require(len(seen) == len(nodes), "存在未连接的节点，请连接或清理")
    require(
        route.get("fallback") or any(n["type"] in ("model", "reject") for n in nodes),
        "需要输出节点或兜底模型",
    )


def validate_routes(routing, catalog):
    routes = routing.get("routes", {})
    require(isinstance(routes, dict), "路由列表格式错误")
    taken = {x.casefold() for k, p in catalog.items() for x in (k, p["logical_id"])}
    for key, route in routes.items():
        require(
            isinstance(key, str)
            and re.fullmatch(r"[\w-]{1,64}", key)
            and (PREFIX + key).casefold() not in taken,
            "ID 无效或重复",
        )
        taken.add((PREFIX + key).casefold())
        validate_graph(route, catalog)
    require(
        not routes or routing.get("default_route") in routes, "请选择 auto 对应的路由"
    )
    return routes
