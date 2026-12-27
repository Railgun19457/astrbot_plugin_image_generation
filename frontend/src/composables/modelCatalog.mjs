import { ROUTE_PREFIX } from "../constants/options.mjs";

const fold = (s) => s.trim().toLowerCase();

export function modelGroups(config) {
  const groups = new Map();
  const modelMap = new Map(
    Object.entries(config.models || {}).map(([k, v]) => [fold(k), v]),
  );
  function ensure(id) {
    const key = fold(id);
    if (!groups.has(key)) groups.set(key, { id, channels: [] });
    return groups.get(key);
  }
  for (const id of Object.keys(config.models || {})) ensure(id);
  const order = new Map(
    (config.model_routing?.model_order || []).map((key, i) => [key, i]),
  );
  for (const provider of config.api_providers || []) {
    for (const upstream of provider.available_models || []) {
      const key = provider.name + "/" + upstream;
      const row = provider.model_profiles?.[upstream] || {};
      const remote =
        provider.model_cache?.find((m) => m.id === upstream)?.capabilities ||
        {};
      const logicalId = row.logical_id?.trim() || upstream;
      const shared = modelMap.get(fold(logicalId)) || {};
      const group = ensure(logicalId);
      const effectiveEnabled =
        row.enabled ??
        (remote.enabled === false ? false : shared.enabled ?? remote.enabled ?? true);
      group.channels.push({
        key,
        provider,
        upstream,
        row,
        priority: row.priority ?? remote.priority ?? 0,
        order: order.get(key) ?? Infinity,
        enabled: effectiveEnabled,
      });
    }
  }
  for (const group of groups.values()) {
    group.channels.sort((a, b) => b.priority - a.priority || a.order - b.order);
    group.defaults = config.models?.[group.id] || modelMap.get(fold(group.id)) || {};
  }
  return [...groups.values()];
}

export function modelOptions(config, exactOnly = false) {
  const groups = modelGroups(config);
  const name = (g) => g.defaults.display_name || g.id;
  const title = (g) =>
    groups.some((x) => x !== g && name(x) === name(g))
      ? name(g) + " · " + g.id
      : name(g);
  const collator = new Intl.Collator("zh-CN", {
    numeric: true,
    sensitivity: "base",
  });
  const norm = (s) => String(s || "").replace(/[\s_-]+/g, " ").trim();
  const providerOrder = new Map(
    (config.api_providers || []).map((p, i) => [p.name, i]),
  );
  const logical = groups
    .filter((g) => g.channels.length)
    .map((g) => ({
      title: title(g),
      aliases: g.defaults.aliases,
      value: g.id,
      subtitle: "按优先级选择供应商",
      group: "logical",
      props: { disabled: !g.channels.some((c) => c.enabled) },
    }))
    .sort((a, b) => collator.compare(norm(a.title), norm(b.title)));
  const exact = groups
    .flatMap((g) =>
      g.channels.map((c) => ({
        title: c.provider.name + " / " + title(g),
        aliases: g.defaults.aliases,
        value: c.key,
        subtitle: "指定供应商",
        group: "exact",
        _provider: c.provider.name,
        _model: title(g),
        props: { disabled: !c.enabled },
      })),
    )
    .sort(
      (a, b) =>
        (providerOrder.get(a._provider) ?? Infinity) -
          (providerOrder.get(b._provider) ?? Infinity) ||
        collator.compare(norm(a._model), norm(b._model)),
    )
    .map(({ _provider, _model, ...rest }) => rest);
  const routes = Object.entries(config.model_routing?.routes || {}).map(
    ([id, r]) => ({
      value: ROUTE_PREFIX + id,
      title: r.display_name || id,
      subtitle: "自动路由 · " + id,
      route: true,
      group: "route",
    }),
  );
  return exactOnly ? exact : [...routes, ...logical, ...exact];
}

export function modelLabel(config, value) {
  if (!value) return "";
  const hit = modelOptions(config).find(
    (o) => o.value?.toLowerCase() === String(value).toLowerCase(),
  );
  return hit ? hit.title : value;
}

export function references(config, sessions = []) {
  const rows = [];
  const add = (value, label, page) => {
    if (value) rows.push({ value, label, page });
  };
  add(config.generation.model, "默认模型", "routing");
  for (const s of sessions)
    add(
      s.session_model,
      "会话 · " + (s.umo || s.unified_msg_origin || s.session_model),
      "sessions",
    );
  for (const key of ["preset_templates", "personas"])
    for (const item of config.prompt_templates[key] || [])
      add(
        item.model,
        item.preset_name
          ? "预设 · " + item.preset_name
          : "人设 · " + item.persona_name,
        item.preset_name ? "preset" : "persona",
      );
  for (const s of config.shortcuts)
    add(
      s.parameters?.model,
      "指令 · " + s.aliases.filter(Boolean).join("、"),
      "shortcuts",
    );
  for (const key of config.model_routing.fallback_models)
    add(key, "全局回退", "retry");
  for (const [source, targets] of Object.entries(
    config.model_routing.model_fallbacks,
  )) {
    add(source, "专属回退来源", "retry");
    for (const key of targets) add(key, "专属回退 · " + source, "retry");
  }
  for (const [id, r] of Object.entries(config.model_routing.routes || {})) {
    const label = "路由 · " + (r.display_name || id);
    add(r.fallback, label + " 兜底", "routing");
    for (const n of r.nodes) {
      add(n.settings?.model, label, "routing");
      for (const m of n.settings?.models || []) add(m, label, "routing");
    }
  }
  return rows;
}

export function moveChannel(group, index, offset) {
  const rows = [...group.channels];
  rows.splice(index + offset, 0, ...rows.splice(index, 1));
  const top = Math.max(rows.length, ...rows.map((c) => c.priority));
  rows.forEach(({ provider, upstream, row }, i) => {
    provider.model_profiles = {
      ...provider.model_profiles,
      [upstream]: { ...row, priority: top - i },
    };
  });
}
