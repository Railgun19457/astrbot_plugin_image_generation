// Portable templates never contain credentials or the local model cache.
const jsonKeys = [
  "headers_json",
  "payload_json",
  "query_params_json",
  "submit_json",
  "poll_json",
  "result_json",
  "cancel_json",
  "edit_json",
  "download_headers_json",
  "discovery_json",
];
const generic = {
  __template_key: "custom_http",
  name: "provider_a",
  base_url: "https://api.example.com",
  available_models: ["example-model-v1"],
  capability_options: ["文生图", "图生图", "宽高比", "分辨率"],
  request_mode: "sync",
  endpoint: "/v1/images",
  headers_json: '{"Authorization":"Bearer {api_key}"}',
  payload_json:
    '{"model":"{model}","prompt":"{prompt}","width":"{width}","height":"{height}"}',
  image_result_path: "data.images.*.url",
};
export const examples = {
  "同步 JSON": generic,
  异步任务: {
    ...generic,
    request_mode: "async",
    endpoint: "/v1/jobs",
    success_status_codes: [200, 202],
    submit_json: '{"task_id_path":"data.id"}',
    poll_json: JSON.stringify({
      endpoint: "/v1/jobs/{task_id}",
      status_path: "data.status",
      pending_states: ["pending"],
      running_states: ["running"],
      success_states: ["completed"],
      failure_states: ["failed"],
      cancelled_states: ["cancelled"],
      position_path: "data.position",
      interval_seconds: 5,
    }),
    result_json:
      '{"endpoint":"/v1/jobs/{task_id}/output","image_path":"data.images.*.url"}',
    cancel_json:
      '{"enabled":false,"endpoint":"/v1/jobs/{task_id}","method":"DELETE","success_path":"cancelled"}',
  },
  参考图编辑: {
    ...generic,
    edit_json:
      '{"endpoint":"/v1/edit","multipart_field":"image","body":{"prompt":"{prompt}"}}',
  },
  模型发现: {
    ...generic,
    discovery_json:
      '{"endpoint":"/v1/models","list_path":"data","id_path":"id","fields":{"gif":"gif"}}',
  },
  "OpenAI Images": {
    __template_key: "openai",
    name: generic.name,
    base_url: generic.base_url,
    available_models: generic.available_models,
  },
};
const allowed = new Set([
  ...Object.keys(generic),
  ...jsonKeys,
  "success_status_codes",
  "image_result_type",
  "error_result_path",
  "request_method",
  "model_profiles",
  "retry_policy",
  "retry_count",
  "max_inflight",
  "max_requests",
  "task_timeout",
  "timeout",
  "min_interval_ms",
  "retry_backoff_ms",
]);
const forbidden = ["constructor", "prototype", "__proto__"];
function parse(text) {
  return JSON.parse(text, (key, value) => {
    if (forbidden.includes(key)) throw Error("模板含非法对象键");
    return value;
  });
}
export function preview(text) {
  if (text.length > 262144) throw Error("模板过大");
  const { template_version, provider: p } = parse(text);
  if (
    template_version !== 1 ||
    !["custom_http", "openai"].includes(p?.__template_key)
  )
    throw Error("仅支持版本 1 的通用 HTTP 或 OpenAI 模板");
  if (
    !p.name?.trim() ||
    !Array.isArray(p.available_models) ||
    !p.available_models.every(
      (x) => typeof x === "string" && !forbidden.includes(x),
    )
  )
    throw Error("请检查名称及模型列表");
  const url = new URL(p.base_url);
  if (
    !["http:", "https:"].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash
  )
    throw Error("请使用不含凭据、查询或片段的 HTTP(S) 地址");
  for (const key of Object.keys(p)) {
    if (!allowed.has(key)) throw Error("非模板字段：" + key);
    if (jsonKeys.includes(key) && p[key]) {
      const obj = parse(p[key]);
      if (!obj || typeof obj !== "object" || Array.isArray(obj))
        throw Error(key + " 须为 JSON 对象");
    }
  }
  if (
    p.model_profiles &&
    (Array.isArray(p.model_profiles) || typeof p.model_profiles !== "object")
  )
    throw Error("model_profiles 应为对象");
  for (const row of Object.values(p.model_profiles || {})) {
    if (!row || Array.isArray(row) || typeof row !== "object")
      throw Error("单模型覆盖应为对象");
    for (const field of [
      "aliases",
      "shortcut_commands",
      "tags",
      "aspect_ratios",
      "resolutions",
      "sizes",
    ]) {
      if (
        row[field] &&
        (!Array.isArray(row[field]) ||
          !row[field].every((v) => typeof v === "string"))
      )
        throw Error(field + " 应为字符串数组");
    }
  }
  for (const key of [
    "max_requests",
    "task_timeout",
    "max_inflight",
    "retry_count",
    "retry_backoff_ms",
    "min_interval_ms",
    "timeout",
  ]) {
    if (
      key in p &&
      (!Number.isInteger(p[key]) ||
        p[key] < 0 ||
        p[key] > (key === "retry_count" ? 20 : 86400000))
    )
      throw Error(key + " 必须为有效的非负整数");
  }
  if (p.request_mode && !["sync", "async"].includes(p.request_mode))
    throw Error("请求模式无效");
  if (
    p.request_mode === "async" &&
    (!parse(p.submit_json).task_id_path ||
      !parse(p.poll_json).status_path ||
      !parse(p.poll_json).endpoint)
  )
    throw Error("异步任务缺少 ID 或状态路径");
  return p;
}

// Rebuild from known protocol fields instead of trying to enumerate secrets.
export function portable(p) {
  const base =
    p.__template_key === "openai"
      ? examples["OpenAI Images"]
      : p.request_mode === "async"
        ? examples["异步任务"]
        : generic;
  const provider = { ...base };
  if (p.__template_key === "custom_http") {
    for (const [key, values] of Object.entries({
      request_method: ["POST", "GET", "DELETE", "PATCH", "PUT"],
      image_result_type: ["url", "auto", "base64", "data_url"],
      retry_policy: ["legacy", "custom", "inherit", "disabled"],
    })) {
      if (values.includes(p[key])) provider[key] = p[key];
    }
    if (p.edit_json) provider.edit_json = examples["参考图编辑"].edit_json;
    if (p.discovery_json)
      provider.discovery_json = examples["模型发现"].discovery_json;
    const safeFields = [
      "model",
      "prompt",
      "width",
      "height",
      "size",
      "aspect_ratio",
      "resolution",
      "reference_images",
      "image_count",
      "seed",
      "negative_prompt",
    ];
    const body = {};
    for (const [field, value] of Object.entries(
      parse(p.payload_json || "{}"),
    )) {
      if (safeFields.includes(field) && value === "{" + field + "}")
        body[field] = value;
    }
    if (Object.keys(body).length) provider.payload_json = JSON.stringify(body);
  }
  return JSON.stringify({ template_version: 1, provider }, null, 2);
}
