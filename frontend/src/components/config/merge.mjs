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
  models: "模型",
  shortcuts: "快捷指令",
  enable_llm_tool: "LLM 工具",
  user_limits: "使用限制",
  safety_audit: "安全审核",
  generation_task_history: "历史与恢复",
  prompt_templates: "模板",
  personas: "人设",
  preset_templates: "预设",
};
const labelFor = (path) =>
  path.map((k) => (Object.hasOwn(labels, k) ? labels[k] : k)).join(" / ");

export function summarize(base, draft) {
  const rows = [];
  function visit(a, b, path) {
    if (equal(a, b)) return;
    if (object(a) && object(b) && path[0] !== "api_providers") {
      for (const key of new Set([...Object.keys(a), ...Object.keys(b)]))
        visit(a[key], b[key], [...path, key]);
      return;
    }
    const label = path[0] === "api_providers" ? "供应商及渠道" : labelFor(path);
    rows.push({ label, before: describe(path, a), after: describe(path, b) });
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
