export const ROUTE_PREFIX = "@route/";
export const UNSPECIFIED = "不指定";

export const BUILTIN_COMMANDS = [
  "生图",
  "预设",
  "生图任务",
  "生图取消",
  "生图模型",
];

export const FAILURE_KINDS = [
  { title: "模型不可用", value: "unavailable" },
  { title: "请求限流", value: "limit" },
  { title: "连接或超时", value: "network" },
  { title: "服务异常", value: "server" },
  { title: "其他可回退错误", value: "other" },
];

export const FAILURE_LABELS = Object.fromEntries(
  FAILURE_KINDS.map((item) => [item.value, item.title]),
);

export function deepClone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
}
