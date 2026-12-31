import { providerSettings } from "./providers.mjs";
import { apiGet, apiPost } from "../api";
import { review } from "../components/config/merge.mjs";

export function useConfigSave(conflicts, mergeConfig) {
  return async function saveSections(payload) {
    let body = JSON.parse(
      JSON.stringify({ ...payload, schema_version: 2, resolve_conflicts: true }),
    );
    while (true) {
      const configPayload={...body.config};
      if(configPayload.providers) configPayload.providers=configPayload.providers.map(providerSettings);
      const result = await apiPost("page/config/save", {...body,config:configPayload});
      if (!result.conflict) return result;
      const latest = result.config;
      const base = Object.fromEntries(
        Object.keys(body.base).map((key) => [key, latest[key]]),
      );
      const normalize = (data) => {
        const merged = mergeConfig(data);
        return Object.fromEntries(Object.keys(data).map((k) => [k, merged[k]]));
      };
      const args = [normalize(body.base), body.config, normalize(base)];
      const choices = await conflicts.value.ask(review(...args).rows);
      if (choices === "reload")
        return { ...(await apiGet("page/config")), reloaded: true };
      if (!choices) throw Error("未保存，已保留草稿");
      const config = review(...args, choices).result;
      const names = new Set(config.providers?.map((p) => p.name));
      const provider_renames = Object.fromEntries(
        Object.entries(body.provider_renames || {}).filter(
          ([old, name]) => !names.has(old) && names.has(name),
        ),
      );
      const logicalNames = new Set([
        ...Object.keys(config.models || {}).map((k) => k.toLowerCase()),
        ...(config.providers || []).flatMap((p) =>
          (p.available_models || []).map((id) =>
            (p.model_profiles?.[id]?.logical_id || id).trim().toLowerCase(),
          ),
        ),
      ]);
      const model_renames = Object.fromEntries(
        Object.entries(body.model_renames || {}).filter(
          ([old, nextName]) =>
            !logicalNames.has(old.toLowerCase()) &&
            logicalNames.has(nextName.toLowerCase()),
        ),
      );
      body = { ...body, base, config, provider_renames, model_renames };
    }
  };
}
