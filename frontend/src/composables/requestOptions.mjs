export function requestOptions(state, key) {
  const choices = state?.request_options || {};
  const id = key || state?.current_model || "";
  const target = id === "自动" ? "auto" : id.toLowerCase();
  const match = Object.keys(choices).find((k) => k.toLowerCase() === target);
  return match ? choices[match] : { parameters: {} };
}

// A combined control can span disjoint ranges. At least one channel must
// accept the entire combination, including the negative prompt.
function accepts(field, value) {
  if (!field) return false;
  if (field.options && !field.options.includes(value)) return false;
  if (field.type === "list") return Array.isArray(value);
  if (field.type === "bool") return typeof value === "boolean";
  if (!["int", "float"].includes(field.type)) return typeof value === "string";
  if (
    !Number.isFinite(value) ||
    (field.type === "int" && !Number.isInteger(value))
  )
    return false;
  if (value < field.min || value > field.max) return false;
  if (!field.step) return true;
  const steps = (value - (field.min ?? 0)) / field.step;
  return Math.abs(steps - Math.round(steps)) < 1e-8;
}
export function parameterError(state, options, values) {
  const { negative_prompt, ...params } = values;
  if (!negative_prompt && !Object.keys(params).length) return "";
  if (!options.channels) return "";
  if (!options.channels.length) return "当前模型没有可用渠道，请检查供应商配置。";
  if (negative_prompt && !options.negative_prompt)
    return "当前模型不支持负面提示词，请清空负面提示词或更换模型。";
  const valid = options.channels.some((id) => {
    const row = state.request_options[id];
    return (
      (!negative_prompt || row.negative_prompt) &&
      Object.entries(params).every(([key, value]) =>
        accepts(row.parameters[key], value),
      )
    );
  });
  return valid
    ? ""
    : "没有可同时接受这些参数的渠道，请检查参数范围、步进和组合。";
}
