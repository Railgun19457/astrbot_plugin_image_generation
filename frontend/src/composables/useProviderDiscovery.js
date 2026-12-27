import { computed, ref } from "vue";
import { apiPost } from "../api";

export function useProviderDiscovery(
  editor,
  remote,
  codexAuth,
  manualModelInput,
  notify,
  getVersion,
) {
  const addedIds = ref([]);
  const missing = computed(() => {
    const present = new Set(remote.models.map((m) => m.id));
    return remote.fetched
      ? (editor.form.available_models || []).filter(
          (id) => editor.form.discovered_ids?.includes(id) && !present.has(id),
        )
      : [];
  });
  const selectedModelSet = computed(
    () =>
      new Set(
        (editor.form.available_models || [])
          .map((m) => String(m || "").trim())
          .filter(Boolean),
      ),
  );

  function isModelSelected(modelId) {
    return selectedModelSet.value.has(modelId);
  }

  function toggleModelSelection(modelId) {
    const list = [...(editor.form.available_models || [])];
    const idx = list.indexOf(modelId);
    if (idx >= 0) {
      list.splice(idx, 1);
    } else {
      list.push(modelId);
    }
    editor.form.available_models = list;
  }

  function removeSelectedModel(modelId) {
    editor.form.available_models = (editor.form.available_models || []).filter(
      (item) => item !== modelId,
    );
  }

  function addManualModels() {
    const raw = manualModelInput.value.trim();
    if (!raw) {
      return;
    }
    const tokens = raw
      .split(/[\n,，]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    const current = [...(editor.form.available_models || [])];
    const existing = new Set(current);
    for (const token of tokens) {
      if (!existing.has(token)) {
        existing.add(token);
        current.push(token);
      }
    }
    editor.form.available_models = current;
    manualModelInput.value = "";
  }

  const remoteImageCount = computed(
    () => remote.models.filter((item) => item.likely_image).length,
  );

  const remoteSelectedCount = computed(
    () =>
      remote.models.filter((item) => selectedModelSet.value.has(item.id))
        .length,
  );

  const remoteFilterTabs = computed(() => [
    { value: "new", label: "新增 (" + addedIds.value.length + ")" },
    { value: "all", label: `全部 (${remote.models.length})` },
    { value: "image", label: `推荐生图 (${remoteImageCount.value})` },
    { value: "selected", label: `已选 (${remoteSelectedCount.value})` },
  ]);

  const filteredRemoteModels = computed(() => {
    const q = (remote.keyword || "").trim().toLowerCase();
    return remote.models.filter((item) => {
      if (remote.filter === "new" && !addedIds.value.includes(item.id))
        return false;
      if (remote.filter === "image" && !item.likely_image) {
        return false;
      }
      if (
        remote.filter === "selected" &&
        !selectedModelSet.value.has(item.id)
      ) {
        return false;
      }
      if (!q) {
        return true;
      }
      return [item.id, item.name, item.owned_by]
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
  });

  function selectAllFilteredRemote() {
    const current = [...(editor.form.available_models || [])];
    const existing = new Set(current);
    for (const item of filteredRemoteModels.value) {
      if (!existing.has(item.id)) {
        existing.add(item.id);
        current.push(item.id);
      }
    }
    editor.form.available_models = current;
  }

  function unselectAllFilteredRemote() {
    const toRemove = new Set(filteredRemoteModels.value.map((item) => item.id));
    editor.form.available_models = (editor.form.available_models || []).filter(
      (id) => !toRemove.has(id),
    );
  }

  function resetRemoteState() {
    remote.loading = false;
    addedIds.value = [];
    remote.fetched = false;
    remote.error = "";
    remote.sourceUrl = "";
    remote.models = [];
    remote.keyword = "";
    remote.filter = "all";
  }

  async function fetchRemoteModels() {
    const version = getVersion();
    remote.loading = true;
    remote.error = "";
    try {
      const res = await apiPost("page/providers/fetch-models", {
        provider: editor.form,
      });
      if (getVersion() !== version) return;
      if (editor.templateKey === "codex_oauth" && codexAuth.status) {
        codexAuth.status.discovered_models = res.discovered_models || [];
        codexAuth.status.default_controller_model =
          res.default_controller_model || "";
      }
      if (!Array.isArray(res?.models) || !res.models.length)
        throw Error("未获得模型，保留上次缓存");
      const previous = new Set(
        (editor.form.model_cache || []).map((m) => m.id),
      );
      const known = new Set([
        ...(editor.form.discovered_ids || []),
        ...previous,
      ]);
      const ids = res.models.map((m) => m.id);
      const added = ids.filter((id) => !previous.has(id));
      addedIds.value = added;
      editor.form.discovered_ids = [...new Set([...known, ...ids])];
      remote.models = res.models;
      editor.form.model_cache = JSON.parse(JSON.stringify(res.models));
      editor.form.cache_time = new Date().toISOString();
      remote.sourceUrl = res?.source_url || "";
      remote.fetched = true;
      remote.filter =
        remote.models.some((m) => m.likely_image) && remote.models.length > 20
          ? "image"
          : "all";
      notify(
        `已拉取 ${remote.models.length} 个远程模型，其中新增 ${added.length} 个`,
      );
    } catch (error) {
      if (getVersion() !== version) return;
      remote.error = error?.message || "拉取远程模型失败";
      notify(remote.error, "error");
    } finally {
      if (getVersion() === version) remote.loading = false;
    }
  }

  return {
    addedIds,
    missing,
    selectedModelSet,
    isModelSelected,
    toggleModelSelection,
    removeSelectedModel,
    addManualModels,
    remoteFilterTabs,
    filteredRemoteModels,
    selectAllFilteredRemote,
    unselectAllFilteredRemote,
    resetRemoteState,
    fetchRemoteModels,
  };
}
