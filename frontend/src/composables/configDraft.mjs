import { deepClone } from "../constants/options.mjs";

export const copy = deepClone;
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const section = {
  api_providers: "providers",
  models: "models",
  model_routing: "routing",
  shortcuts: "shortcuts",
  enable_llm_tool: "tools",
  generation: "generation",
  generation_runtime: "runtime",
  generation_task_history: "tools_history",
  user_limits: "limits",
  safety_audit: "safety",
};

export function draftSections(base, draft) {
  const result = new Set();
  for (const [key, name] of Object.entries(section)) {
    if (same(base[key], draft[key])) continue;
    if (key === "model_routing") {
      for (const k of Object.keys(draft[key])) {
        if (!same(base[key]?.[k], draft[key][k])) {
          result.add(k === "routes" ? "routing" : "retry");
        }
      }
    } else if (key === "generation_runtime") {
      for (const k of Object.keys(draft[key])) {
        if (!same(base[key]?.[k], draft[key][k])) {
          result.add(/retry/.test(k) ? "retry" : name);
        }
      }
    } else if (key === "generation") {
      for (const field of Object.keys(draft[key])) {
        if (!same(base[key][field], draft[key][field])) {
          result.add({ model: "routing" }[field] || name);
        }
      }
    } else if (key === "api_providers") {
      const withoutProfiles = (list) =>
        list.map(({ model_profiles, ...rest }) => rest);
      if (!same(withoutProfiles(base[key]), withoutProfiles(draft[key]))) {
        result.add(name);
      }
      const baseProfiles = new Map(
        (base[key] || []).map((p) => [p.name, p.model_profiles]),
      );
      const draftProfiles = new Map(
        (draft[key] || []).map((p) => [p.name, p.model_profiles]),
      );
      const profileNames = new Set([
        ...baseProfiles.keys(),
        ...draftProfiles.keys(),
      ]);
      for (const providerName of profileNames) {
        if (!same(baseProfiles.get(providerName), draftProfiles.get(providerName))) {
          result.add("models");
          break;
        }
      }
    } else {
      result.add(name);
    }
  }
  return [...result];
}

export const libraryKey = (kind) =>
  kind === "persona" ? "personas" : "preset_templates";

// Preserve the original revision of any unpublished sibling library.
export function mergeLibrary(base, draft, server, key) {
  const next = copy(server);
  const saved = copy(server);
  for (const field of Object.keys(draft)) {
    if (field !== key && !same(base[field], draft[field])) {
      next[field] = draft[field];
      saved[field] = base[field];
    }
  }
  return { next, saved };
}
