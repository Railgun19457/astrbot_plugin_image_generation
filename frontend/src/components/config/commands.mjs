const reserved = new Set([
  "生图",
  "生图任务",
  "生图重发",
  "生图取消",
  "生图模型",
  "预设",
  "auto",
  "自动",
]);

export function commandRows(config) {
  const rows = [];
  const counts = new Map();
  function add(commands, source, target) {
    for (const name of commands || []) {
      const key = String(name).toLowerCase();
      counts.set(key, (counts.get(key) || 0) + 1);
      rows.push({ name, key, source, target });
    }
  }
  add(config.model_routing.command_aliases, "通用", "生图");
  for (const provider of config.api_providers) {
    for (const id of provider.available_models || []) {
      const profile = provider.model_profiles?.[id];
      const remote = provider.model_cache?.find(
        (m) => m.id === id,
      )?.capabilities;
      add(
        profile?.shortcut_commands ?? remote?.shortcut_commands,
        "模型",
        provider.name + "/" + id,
      );
    }
  }
  const templates = config.prompt_templates;
  for (const [field, label, prop] of [
    ["preset_templates", "预设", "preset_name"],
    ["personas", "人设", "persona_name"],
  ]) {
    for (const item of templates[field] || []) {
      if (!(templates.shortcuts_enabled ?? item.shortcut_enabled)) continue;
      const name = item[prop] || item.name;
      add(
        item.shortcut_commands?.length ? item.shortcut_commands : [name],
        label,
        name,
      );
    }
  }
  return rows.map((row) => ({
    ...row,
    issue: reserved.has(row.key)
      ? "保留名称"
      : counts.get(row.key) > 1
        ? "名称重复"
        : !/^[\p{L}\p{N}_.-]{1,64}$/u.test(row.key)
          ? "格式无效"
          : "",
  }));
}
