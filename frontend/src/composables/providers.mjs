export function newModel(id, capabilities = {}) {
  return { id, capabilities, parameters: {} };
}

export function modelIds(provider) {
  return provider.models.map((model) => model.id);
}

export function selectModels(provider, values) {
  const models = new Map(provider.models.map((row) => [row.id, row]));
  const ids = values
    .flatMap((value) => value.split(/[,，\n]+/))
    .map((id) => id.trim())
    .filter(Boolean);
  provider.models = [...new Set(ids)].map(
    (id) => models.get(id) ?? newModel(id),
  );
}
export function newProviderId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

export function createProvider(type, template, existing) {
  const form = existing
    ? JSON.parse(JSON.stringify(existing))
    : {
        id: newProviderId(),
        type,
        name: "",
        enabled: true,
        config: {},
        defaults: {},
        models: [],
      };
  if (template.oauth) form.config.__oauth_id ||= newProviderId();
  const fields = template.items;
  if (!existing) {
    form.name =
      fields.name?.default || template.name.replace(/接口.*$/, "").trim();
    selectModels(form, fields.available_models?.default || []);
  }
  for (const [key, meta] of Object.entries(fields)) {
    if (["provider", "defaults"].includes(meta.scope)) continue;
    if (key in form.config) continue;
    if ("default" in meta)
      form.config[key] = JSON.parse(JSON.stringify(meta.default));
    else if (["list", "file", "template_list"].includes(meta.type))
      form.config[key] = [];
    else if (meta.type === "object") form.config[key] = {};
  }
  return form;
}
