// The editor indexes model rows for quick lookup. The wire format keeps order.
export function editProvider({
  id,
  type,
  name,
  enabled,
  config,
  defaults,
  models,
}) {
  const form = {
    ...config,
    id,
    type,
    name,
    enabled,
    defaults,
    available_models: models.map((m) => m.id),
    model_profiles: {},
  };
  if ("negative_prompt" in defaults)
    form.negative_prompt = defaults.negative_prompt;
  for (const m of models) {
    const row = { ...m.capabilities };
    if (m.enabled !== undefined) row.enabled = m.enabled;
    if (m.specs) row.parameters = m.specs;
    if (Object.keys(m.parameters || {}).length) row.values = m.parameters;
    if (Object.keys(row).length) form.model_profiles[m.id] = row;
  }
  return form;
}

export function providerSettings(form) {
  const {
    id,
    type,
    name,
    enabled = true,
    defaults = {},
    negative_prompt,
    available_models = [],
    model_profiles = {},
    ...config
  } = form;
  const models = available_models.map((mid) => {
    const {
      parameters: specs,
      values = {},
      ...capabilities
    } = model_profiles[mid] || {};
    const row = { id: mid, capabilities, parameters: values };
    if ("enabled" in capabilities) {
      row.enabled = capabilities.enabled;
      delete capabilities.enabled;
    }
    if (specs) row.specs = specs;
    return row;
  });
  const params = { ...defaults };
  if (negative_prompt !== undefined) params.negative_prompt = negative_prompt;
  return { id, type, name, enabled, config, defaults: params, models };
}

export function editorConfig(config) {
  return config.providers
    ? { ...config, providers: config.providers.map(editProvider) }
    : config;
}
