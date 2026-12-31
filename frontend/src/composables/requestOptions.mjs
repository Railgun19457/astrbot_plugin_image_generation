export function requestOptions(state = {}, key) {
  const entries = Object.entries(state.request_options || {}).filter(
    ([id]) =>
      id === key || state.model_channels?.[id] === key || state.routes?.[key],
  );
  const rows = entries.map(([, item]) => item);
  return {
    ...(rows.length === 1 ? rows[0] : {}),
    gif: rows.some((i) => i.gif),
    native: rows.some((i) => i.native),
    edit: rows.some((i) => i.edit),
    negative_prompt: entries.some(([, item]) => item.negative_prompt),
    parameters: Object.assign(
      {},
      ...entries.map(([, item]) => item.parameters),
    ),
  };
}
