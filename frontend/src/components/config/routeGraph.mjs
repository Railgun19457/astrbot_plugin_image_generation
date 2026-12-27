import { modelGroups } from "../../composables/modelCatalog.mjs";
import { ROUTE_PREFIX } from "../../constants/options.mjs";

export const types = {
  start: "开始",
  has_refs: "是否有参考图",
  keyword: "关键词匹配",
  references: "参考图数量",
  count: "生成张数",
  edit: "是否编辑",
  gif: "是否 GIF",
  ratio: "宽高比",
  resolution: "分辨率",
  pixels: "像素尺寸",
  presets: "预设",
  personas: "人设",
  source: "请求来源",
  session_type: "会话类型",
  user: "用户",
  session: "会话",
  available: "模型可用性",
  weight: "权重分流",
  model: "使用模型",
  reject: "拒绝请求",
};

export const CORE_NODES = [
  "has_refs",
  "keyword",
  "edit",
  "gif",
  "model",
  "reject",
];

export const EXTRA_NODES = [
  "references",
  "resolution",
  "ratio",
  "weight",
  "pixels",
  "count",
  "presets",
  "personas",
  "source",
  "session_type",
  "user",
  "session",
  "available",
];

export const binary = ["has_refs", "edit", "gif", "available"];
export const numeric = ["count", "references"];
export const operations = {
  eq: "等于",
  gt: "大于",
  gte: "至少",
  lt: "小于",
  lte: "至多",
  range: "范围",
};
export const uid = () => Math.random().toString(36).slice(2, 12);
export function branch(t, values = []) {
  const id = uid();
  if (t === "weight") return { id, weight: 1 };
  if (numeric.includes(t)) return { id, op: "gte", value: 1, max: 2 };
  return { id, values, mode: "any" };
}
export function node(type) {
  const settings = {};
  if (type === "model") settings.models = [];
  else if (type === "reject") settings.message = "";
  else if (type === "available") settings.model = "";
  else if (!binary.includes(type) && type !== "start") {
    settings.branches = [branch(type)];
    if (type === "keyword")
      Object.assign(settings, { merged: false, ignore_case: true });
  }
  return { id: uid(), type, settings };
}
export function ports(n) {
  const t = n.type,
    s = n.settings || {};
  if (t === "start") return [{ id: "next", label: "输入请求" }];
  if (t === "available")
    return [
      { id: "yes", label: "可用" },
      { id: "no", label: "不可用" },
    ];
  if (binary.includes(t))
    return [
      { id: "yes", label: "是" },
      { id: "no", label: "否" },
    ];
  if (!s.branches) return [];
  const total = s.branches.reduce((a, b) => a + (Number(b.weight) || 0), 0);
  const outputs = s.branches.map((b) => ({
    id: b.id,
    label:
      t === "weight"
        ? (((b.weight || 0) * 100) / (total || 1)).toFixed(1) + "%"
        : numeric.includes(t)
          ? operations[b.op] +
            " " +
            b.value +
            (b.op === "range" ? " – " + b.max : "")
          : b.values.join("、") || "待配置",
  }));
  if (t !== "weight") outputs.push({ id: "other", label: "其他 / 未匹配" });
  return outputs;
}
export function graphFor(type = "has_refs", display_name = "") {
  const start = node("start"),
    graph = {
      display_name,
      fallback: "",
      nodes: [start],
      edges: [],
      layout: {},
    };
  const judge = node(type === "blank" ? "has_refs" : type);
  graph.nodes.push(judge);
  graph.edges.push({ source: start.id, port: "next", target: judge.id });
  for (const p of ports(judge)) {
    const target = node("model");
    graph.nodes.push(target);
    graph.edges.push({ source: judge.id, port: p.id, target: target.id });
  }
  graph.layout = layout(graph);
  return graph;
}
export function layout(g) {
  const depth = new Map(),
    offset = {},
    positions = {};
  for (let i = 0; i < g.nodes.length; i++)
    for (const e of g.edges)
      depth.set(
        e.target,
        Math.max(depth.get(e.target) || 0, (depth.get(e.source) || 0) + 1),
      );
  for (const n of g.nodes) {
    const d = depth.get(n.id) || 0;
    const h =
      n.type === "start" || ["has_refs", "edit", "gif"].includes(n.type)
        ? 135
        : n.type === "model" || n.type === "reject" || n.type === "available"
          ? 185
          : 150 + (n.settings?.branches?.length || 1) * 96;
    positions[n.id] = { x: d * 340, y: offset[d] || 0 };
    offset[d] = (offset[d] || 0) + h + 28;
  }
  return positions;
}
export function reachable(g, start) {
  const nodes = new Map((g.nodes || []).map((n) => [n.id, n]));
  const portSets = new Map(
    (g.nodes || []).map((n) => [n.id, new Set(ports(n).map((p) => p.id))]),
  );
  const found = new Set([start]);
  for (let i = 0; i < (g.nodes || []).length; i++) {
    for (const e of g.edges || []) {
      if (
        found.has(e.source) &&
        nodes.has(e.target) &&
        portSets.get(e.source)?.has(e.port)
      ) {
        found.add(e.target);
      }
    }
  }
  return found;
}

export function checkRoutes(config) {
  const routing = config.model_routing;
  const groups = modelGroups(config);
  const valid = new Set(
    groups
      .filter((g) => g.channels.some((c) => c.enabled))
      .map((g) => g.id.toLowerCase()),
  );
  const taken = new Set(
    groups.flatMap((g) => [
      g.id.toLowerCase(),
      ...g.channels.map((c) => c.key.toLowerCase()),
    ]),
  );
  for (const [id, g] of Object.entries(routing.routes || {})) {
    const fail = (m) => {
      throw Error("自动路由 " + id + " · " + m);
    };
    if (!/^[\p{L}\d_-]{1,64}$/u.test(id)) fail("路由 ID 无效");
    const routeKey = (ROUTE_PREFIX + id).toLowerCase();
    if (taken.has(routeKey)) fail("路由 ID 重复或与模型冲突");
    taken.add(routeKey);

    const nodes = g.nodes || [];
    if (!nodes.length || nodes.length > 256) fail("节点数量超出允许范围");
    const starts = nodes.filter((n) => n.type === "start");
    if (starts.length !== 1) fail("必须且只能有一个开始节点");
    const start = starts[0];
    if (reachable(g, start.id).size !== nodes.length) fail("存在孤立节点");
    if (
      !g.fallback &&
      !nodes.some((n) => ["model", "reject"].includes(n.type))
    )
      fail("请设置输出或兜底模型");
    if (g.fallback && !valid.has(String(g.fallback).toLowerCase()))
      fail("兜底模型不可用");

    for (const n of nodes) {
      const s = n.settings || {};
      if (
        n.type === "model" &&
        (!Array.isArray(s.models) ||
          !s.models.length ||
          s.models.some((k) => !valid.has(String(k || "").toLowerCase())))
      )
        fail("请选择可用模型");
      if (
        n.type === "available" &&
        !valid.has(String(s.model || "").toLowerCase())
      )
        fail("请选择待判断的模型");
      if (s.branches) {
        if (!Array.isArray(s.branches) || !s.branches.length || s.branches.length > 100)
          fail("分支数量无效");
        if (n.type === "weight") {
          const validWeights = s.branches.every(
            (b) =>
              typeof b.weight === "number" &&
              Number.isFinite(b.weight) &&
              b.weight >= 0 &&
              b.weight <= 1e9,
          );
          if (!validWeights || !s.branches.some((b) => b.weight > 0))
            fail("权重无效");
        } else if (numeric.includes(n.type)) {
          for (const b of s.branches) {
            if (
              !Number.isInteger(b.value) ||
              b.value < 0 ||
              b.value > 1e9 ||
              (b.op === "range" &&
                (!Number.isInteger(b.max) ||
                  b.max < b.value ||
                  b.max > 1e9))
            )
              fail("数值条件无效（须为非负整数且范围上限不小于下限）");
          }
        } else {
          if (
            s.branches.some(
              (b) =>
                !Array.isArray(b.values) ||
                !b.values.length ||
                b.values.some((v) => typeof v !== "string" || !v.trim()),
            )
          )
            fail("请填写有效的分支条件");
        }
      }
    }
    for (const e of g.edges || []) {
      if (e.target === start.id || reachable(g, e.target).has(e.source))
        fail("不能循环连线");
    }
  }
}
