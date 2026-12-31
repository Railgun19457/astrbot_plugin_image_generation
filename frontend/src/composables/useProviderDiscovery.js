import { modelIds } from "./providers.mjs";
import { computed, onBeforeUnmount } from "vue";
import { apiPost } from "../api";

export function useProviderDiscovery(editor, remote, codexAuth, notify) {
  let disposed = false;
  onBeforeUnmount(() => {
    disposed = true;
  });
  const missing = computed(() => {
    const present = new Set(remote.models.map((m) => m.id));
    return remote.fetched
      ? modelIds(editor.form).filter(
          (id) =>
            editor.form.config.discovered_ids?.includes(id) && !present.has(id),
        )
      : [];
  });
  function resetRemoteState() {
    remote.loading = false;
    remote.fetched = false;
    remote.error = "";
    remote.models = [];
  }

  async function fetchRemoteModels(testOnly = false) {
    remote.loading = true;
    remote.error = "";
    try {
      const res = await apiPost("page/providers/fetch-models", {
        provider: editor.form,
      });
      if (disposed) return;
      if (testOnly) {
        notify("模型列表连接成功");
        return;
      }
      if (codexAuth.status) {
        codexAuth.status.discovered_models = res.discovered_models || [];
        codexAuth.status.default_controller_model =
          res.default_controller_model || "";
      }
      if (!Array.isArray(res?.models) || !res.models.length)
        throw Error("未获得模型，保留上次缓存");
      const previous = new Set(
        (editor.form.config.model_cache || []).map((m) => m.id),
      );
      const known = new Set([
        ...(editor.form.config.discovered_ids || []),
        ...previous,
      ]);
      const ids = res.models.map((m) => m.id);
      const added = ids.filter((id) => !previous.has(id));
      editor.form.config.discovered_ids = [...new Set([...known, ...ids])];
      remote.models = res.models;
      editor.form.config.model_cache = JSON.parse(JSON.stringify(res.models));
      editor.form.config.cache_time = new Date().toISOString();
      remote.fetched = true;
      notify(
        `已拉取 ${remote.models.length} 个远程模型，其中新增 ${added.length} 个`,
      );
    } catch (error) {
      if (disposed) return;
      remote.error = error?.message || "拉取远程模型失败";
      notify(remote.error, "error");
    } finally {
      if (!disposed) remote.loading = false;
    }
  }

  return {
    missing,
    resetRemoteState,
    fetchRemoteModels,
  };
}
