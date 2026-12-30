import { checkRoutes } from "../components/config/routeGraph.mjs";
import { BUILTIN_COMMANDS } from "../constants/options.mjs";

export function validateConfig(draft) {
  for (const provider of draft.api_providers) {
    for (const [model, row] of Object.entries(provider.model_profiles || {})) {
      if (typeof row.parameters === "string") {
        throw Error(model + " 的扩展参数应为 JSON 对象");
      }
      for (const key of Object.keys(row)) {
        if (row[key] == null || row[key] === "") delete row[key];
      }
    }
  }

  checkRoutes(draft);
  const used = new Set(BUILTIN_COMMANDS);
  for (const [index, row] of draft.shortcuts.entries()) {
    if (!row.aliases.length) {
      throw Error("第 " + (index + 1) + " 条快捷指令缺少别名");
    }
    for (const alias of row.enabled === false ? [] : row.aliases) {
      if (used.has(alias.toLowerCase())) {
        throw Error("快捷指令名称重复或占用已有命令 · " + alias);
      }
      used.add(alias.toLowerCase());
    }
    const params = row.parameters || {};
    if (params.pixels && (params.resolution || params.ratio)) {
      throw Error(
        "快捷指令 " + row.aliases[0] + " 的像素尺寸与比例、分辨率互斥",
      );
    }
  }
}
