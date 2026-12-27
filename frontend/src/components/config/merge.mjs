import { FAILURE_LABELS } from "../../constants/options.mjs";

// Keep arrays ordered. Only descend into lists with stable identities.
const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const object = (x) => x && typeof x === "object" && !Array.isArray(x);
const identity = {
  api_providers: (r) => r.name,
  preset_templates: (r) => r.preset_name || r.name,
  personas: (r) => r.persona_name || r.name,
};

function describe(path, v) {
  if (v === undefined) return "未设置";
  if (
    path[0] === "api_providers" ||
    /key|token|secret|password|header|proxy|url|(?:^|[._])images?$|credential/i.test(
      path.join("."),
    )
  )
    return "内容已隐藏";
  if (Array.isArray(v) && v.some(object))
    return (
      v.map((x) => x.preset_name || x.persona_name || x.name).join("、") ||
      "空列表"
    );
  if (object(v)) return "已配置";
  return JSON.stringify(v);
}

const labels = {
  generation: "生成与结果",
  generation_runtime: "运行控制",
  default_image_count: "默认出图数量",
  max_image_count: "单次最大出图数量",
  max_images_per_message: "单条消息图片上限",
  default_resolution: "默认分辨率",
  default_aspect_ratio: "默认宽高比",
  model_routing: "路由与回退",
  max_attempts: "最多尝试组合数",
  failures: "换供应商条件",
  model_failures: "换模型条件",
  retry_errors: "原地重试条件",
  retry_interval_ms: "重试间隔",
  routes: "自动路由",
  supports_pixels: "支持像素尺寸",
  supports_ratio: "支持宽高比",
  supports_resolution: "支持分辨率",
  logical_id: "逻辑模型",
  retry_backoff_ms: "重试间隔覆盖",
  min_interval_ms: "最短提交间隔",
  max_requests: "并发请求数",
  max_retry_attempts: "重试次数",
  proxy: "代理地址",
  discovery_json: "模型列表端点",
  size_policy: "尺寸策略",
  default_size: "默认像素尺寸",
  output_format: "输出格式",
  auto_gif: "自动识别 GIF",
  enable_streaming: "流式请求",
  api_keys: "API 密钥",
  workflow_file: "工作流文件",
  available_models: "接入模型",
  model_profiles: "模型配置",
  model_cache: "模型候选",
  cache_time: "模型列表刷新时间",
  base_url: "接口地址",
  timeout: "超时",
  model: "模型",
  parameters: "参数",
  aliases: "模型别名",
  enabled: "启用",
  priority: "优先级",
  edit: "图片编辑",
  gif: "GIF",
  references: "参考图",
  min_refs: "最少参考图",
  max_refs: "最多参考图",
  agent_delivery: "AI 决定投递",
  display_name: "显示名称",
  text_to_image: "文生图",
  aspect_ratios: "宽高比",
  resolutions: "分辨率",
  sizes: "像素尺寸",
  description: "用途说明",
  fallback_models: "回退顺序",
  enable_fallback_models: "跨模型回退",
  enable_cross_channel_retry: "跨供应商重试",
  target: "目标指令",
  count: "数量",
  prompt: "提示词",
  models: "模型",
  shortcuts: "快捷指令",
  enable_llm_tool: "LLM 工具",
  user_limits: "使用限制",
  safety_audit: "安全审核",
  generation_task_history: "历史与恢复",
  prompt_templates: "模板",
  personas: "人设",
  preset_templates: "预设",
  session_models: "会话模型绑定",
};
const labelFor = (path) =>
  path.map((k) => (Object.hasOwn(labels, k) ? labels[k] : k)).join(" / ");

export function summarize(base, draft) {
  const rows = [];
  function visit(a, b, path) {
    if (equal(a, b)) return;
    const key = path.at(-1);
    if (path[0] === "model_routing" && path[1] === "routes" && path.length === 3) {
      const summary = (g) =>
        g
          ? [
              g.display_name || key,
              g.nodes.length + " 个节点",
              g.edges.length + " 条连线",
              g.fallback ? "兜底 " + g.fallback : "无兜底",
            ].join(" · ")
          : "未设置";
      const change = !a
        ? "新增"
        : !b
          ? "删除"
          : !equal(a.nodes, b.nodes)
            ? "修改节点"
            : !equal(a.edges, b.edges)
              ? "调整连线"
              : !equal(a.layout, b.layout)
                ? "调整布局"
                : "修改属性";
      rows.push({
        label: "自动路由 / " + key + " · " + change,
        before: summary(a),
        after: summary(b),
      });
      return;
    }
    if (
      path[0] === "api_providers" &&
      path.length === 3 &&
      key === "discovered_ids"
    )
      return;
    if (
      path[0] === "api_providers" &&
      path.length === 3 &&
      key === "cache_time"
    ) {
      rows.push({
        label: "供应商 / " + path[1] + " / 模型列表",
        before: "已刷新",
        after: "已刷新",
      });
      return;
    }
    const provider = path[0] === "api_providers";
    if (
      provider &&
      key === "available_models" &&
      Array.isArray(a) &&
      Array.isArray(b)
    ) {
      const removed = a.filter((v) => !b.includes(v)),
        added = b.filter((v) => !a.includes(v));
      if (removed.length || added.length) {
        const label = "供应商 / " + path[1] + " / 接入模型";
        if (removed.length)
          rows.push({ label, before: removed.join("、"), after: "未设置" });
        if (added.length)
          rows.push({ label, before: "未设置", after: added.join("、") });
        return;
      }
    }
    const name =
      key === "shortcuts"
        ? (r) => (r.aliases?.length ? "/" + r.aliases.join("、/") : "")
        : Object.hasOwn(identity, key)
          ? identity[key]
          : null;
    if (name && Array.isArray(a) && Array.isArray(b)) {
      const maps = [a, b].map((list) => new Map(list.map((r) => [name(r), r])));
      if (
        maps.every(
          (m, i) => m.size === [a, b][i].length && [...m.keys()].every(Boolean),
        )
      ) {
        for (const id of new Set(maps.flatMap((m) => [...m.keys()])))
          visit(maps[0].get(id), maps[1].get(id), [...path, id]);
        if (
          equal([...maps[0].keys()].sort(), [...maps[1].keys()].sort()) &&
          !equal(a.map(name), b.map(name))
        )
          visit(a.map(name), b.map(name), [...path, "顺序"]);
        return;
      }
    }
    const hidden =
      provider &&
      path.length > 2 &&
      ![
        "available_models",
        "max_requests",
        "max_retry_attempts",
        "retry_backoff_ms",
        "output_format",
        "auto_gif",
        "enable_streaming",
        "timeout",
        "model_profiles",
        "priority",
        "enabled",
        "logical_id",
        "edit",
        "gif",
        "references",
        "min_refs",
        "max_refs",
        "sizes",
        "text_to_image",
        "aspect_ratios",
        "resolutions",
        "default_size",
        "size_policy",
        "max_inflight",
        "min_interval_ms",
      ].includes(
        path[2] === "model_profiles" && path.length === 4
          ? "model_profiles"
          : key,
      );
    if (
      !hidden &&
      ((object(a) && object(b)) ||
        ((key === "model_profiles" || path.at(-2) === "model_profiles") &&
          (object(a) || object(b))))
    ) {
      for (const k of new Set([
        ...Object.keys(a || {}),
        ...Object.keys(b || {}),
      ]))
        visit(a?.[k], b?.[k], [...path, k]);
      return;
    }
    const title =
      path.join(".") === "generation.model"
        ? "路由与回退 / 默认模型"
        : labelFor(path).replace(/^api_providers/, "供应商");
    function value(v) {
      if (v === undefined) return "未设置";
      if (hidden) return "已配置";
      if (
        ["failures", "model_failures", "retry_errors"].includes(key) &&
        Array.isArray(v)
      ) {
        return v.map((k) => FAILURE_LABELS[k] || k).join("、") || "无";
      }
      if (object(v))
        return key === "model_cache" ? "已刷新" : v.target || "已配置";
      if (typeof v === "boolean") return v ? "开启" : "关闭";
      if (
        provider &&
        typeof v === "string" &&
        [
          "logical_id",
          "default_size",
          "size_policy",
          "references",
          "output_format",
        ].includes(key)
      )
        return v || "空";
      if (
        provider &&
        (typeof v === "number" ||
          (Array.isArray(v) && v.every((x) => typeof x === "string")))
      )
        return Array.isArray(v) ? v.join("、") || "无" : String(v);
      const text = describe(path, v);
      return text === "内容已隐藏"
        ? text
        : typeof v === "string"
          ? v || "空"
          : Array.isArray(v) && v.every((x) => typeof x === "string")
            ? v.join("、") || "无"
            : text;
    }
    rows.push({ label: title, before: value(a), after: value(b) });
  }
  visit(base, draft, []);
  return rows;
}

export function review(base, local, latest, choices = {}) {
  const rows = [];
  function visit(old, mine, live, path) {
    if (equal(mine, old) || equal(mine, live)) return live;
    if (equal(live, old)) return mine;
    const values = [old, mine, live];
    if (values.every(object)) {
      const keys = new Set(values.flatMap(Object.keys));
      return Object.fromEntries(
        [...keys]
          .map((k) => [k, visit(old[k], mine[k], live[k], [...path, k])])
          .filter(([, v]) => v !== undefined),
      );
    }
    const key = path.at(-1);
    if (values.every(Array.isArray) && Object.hasOwn(identity, key)) {
      const id = identity[key];
      const names = values.map((a) => a.map(id));
      if (
        names.every(
          (a) =>
            a.every(Boolean) &&
            a.length === new Set(a).size &&
            equal(a, names[0]),
        )
      )
        return mine.map((r, i) => visit(old[i], r, live[i], [...path, id(r)]));
    }
    const code = JSON.stringify(path);
    const [before, draft, current] = values.map((v) => describe(path, v));
    rows.push({ code, label: labelFor(path), before, draft, current });
    return choices[code] === "mine" ? mine : live;
  }
  const result = visit(base, local, latest, []);
  return { rows, result };
}
