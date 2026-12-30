import { computed, ref } from "vue";
import { shortcutDraft } from "../components/config/commands.mjs";
import { copy, mergeLibrary } from "./configDraft.mjs";
import { modelGroups } from "./modelCatalog.mjs";
import { useConfigSave } from "./useConfigSave.js";

export function useConfigWorkspace(loaded, library) {
  const automaticCommands = ref([]);
  const shortcutWarnings = ref([]);
  const schema = ref({});
  const savedSnapshot = ref("");
  const serverBaseline = ref({});
  const draft = ref({});
  const currentModel = ref("");
  const availableModels = ref([]);
  const knownSessions = ref([]);
  const sessionModelsDraft = ref({});
  const savedSessionModels = ref({});
  const chatProviders = ref([]);

  const draftSessions = computed(() =>
    Object.entries(sessionModelsDraft.value).map(([umo, session_model]) => ({
      umo,
      session_model,
    })),
  );
  const sessionModelsDirty = computed(
    () =>
      loaded.value &&
      JSON.stringify(sessionModelsDraft.value) !==
        JSON.stringify(savedSessionModels.value),
  );

  // The server fills all persisted defaults. Only editor-only fields belong here.
  function mergeConfig(raw) {
    return { ...raw, shortcuts: (raw.shortcuts || []).map(shortcutDraft) };
  }

  const changes = computed(() => {
    if (!loaded.value) return [];
    const snapshot = JSON.parse(savedSnapshot.value);
    return Object.keys(draft.value).filter(
      (key) =>
        JSON.stringify(snapshot[key]) !== JSON.stringify(draft.value[key]),
    );
  });
  const here = (key) => (key === "prompt_templates") === Boolean(library.value);
  const logicalRenames = ref(new Map());
  function renameLogical(from, to) {
    const original =
      [...logicalRenames.value].find(([, name]) => name === from)?.[0] ?? from;
    const saved = JSON.parse(savedSnapshot.value);
    if (
      modelGroups(saved).some(
        (g) => g.id.toLowerCase() === original.toLowerCase(),
      )
    ) {
      if (original === to) logicalRenames.value.delete(original);
      else logicalRenames.value.set(original, to);
    }
    const move = (v) => (v?.toLowerCase() === from.toLowerCase() ? to : v);
    previewMove(move);
  }
  function previewMove(move) {
    draft.value.routing.default_model = move(draft.value.routing.default_model);
    const routing = draft.value.routing;
    for (const r of Object.values(routing.routes)) {
      if (r.fallback) r.fallback = move(r.fallback);
      for (const { settings: s } of r.nodes) {
        if (s?.model) s.model = move(s.model);
        if (s?.models) s.models = s.models.map(move);
      }
    }
    const fallback = draft.value.failover.cross_model;
    fallback.defaults = fallback.defaults.map(move);
    const nextFallbacks = {};
    for (const [key, chain] of Object.entries(fallback.overrides)) {
      nextFallbacks[move(key)] = chain.map(move);
    }
    fallback.overrides = nextFallbacks;
    for (const command of draft.value.shortcuts) {
      if (command.parameters?.model)
        command.parameters.model = move(command.parameters.model);
    }
    for (const [umo, model] of Object.entries(sessionModelsDraft.value)) {
      sessionModelsDraft.value[umo] = move(model);
    }
  }
  const renames = ref(new Map());
  function rememberRename(from, to) {
    previewMove((value) =>
      value?.startsWith(from + "/") ? to + value.slice(from.length) : value,
    );
    const original =
      [...renames.value].find(([, name]) => name === from)?.[0] ?? from;
    if (
      !JSON.parse(savedSnapshot.value).api_providers.some(
        (p) => p.name === original,
      )
    )
      return;
    if (original === to) renames.value.delete(original);
    else renames.value.set(original, to);
  }

  function applyPayload(data) {
    renames.value.clear();
    logicalRenames.value.clear();
    automaticCommands.value = data.automatic_commands || [];
    shortcutWarnings.value = data.shortcut_warnings || [];
    schema.value = data.schema || {};
    serverBaseline.value = copy(data.config);
    const merged = mergeConfig(data.config);
    draft.value = merged;
    savedSnapshot.value = JSON.stringify(merged);
    currentModel.value = data.current_model || "";
    availableModels.value = data.available_models || [];
    knownSessions.value = data.known_sessions || [];
    sessionModelsDraft.value = copy(data.session_models || {});
    savedSessionModels.value = copy(data.session_models || {});
    chatProviders.value = data.chat_providers || [];
    loaded.value = true;
  }

  const conflicts = ref(null);
  const saveSections = useConfigSave(conflicts, mergeConfig);
  function discardConfig() {
    renames.value.clear();
    logicalRenames.value.clear();
    const snapshot = JSON.parse(savedSnapshot.value);
    for (const key of changes.value.filter(here))
      draft.value[key] = snapshot[key];
    sessionModelsDraft.value = copy(savedSessionModels.value);
  }
  async function saveAutomaticCommand(row, options) {
    const field = row.kind === "模型" ? "models" : "prompt_templates";
    const original = serverBaseline.value[field];
    const next = copy(original);
    if (field === "models") {
      const key = Object.keys(next).find(k => k.toLowerCase() === row.name.toLowerCase()) ?? row.name;
      next[key] = { ...next[key], auto_shortcut: copy(options) };
    } else {
      const list = row.kind === "人设" ? next.personas : next.preset_templates;
      const entry = list.find(item => item.name.trim() === row.name);
      if (!entry) throw Error("模板已变更，请刷新后重试");
      entry.auto_shortcut = copy(options);
    }
    const data = await saveSections({ base: { [field]: original }, config: { [field]: next } });
    applyPayload(data);
    return data;
  }
  async function saveLibrary(key, snapshot) {
    const base = snapshot.prompt_templates;
    const data = await saveSections({
      base: { prompt_templates: base },
      config: {
        prompt_templates: {
          ...base,
          [key]: draft.value.prompt_templates[key],
        },
      },
    });
    const { next, saved } = mergeLibrary(
      base,
      draft.value.prompt_templates,
      mergeConfig(data.config).prompt_templates,
      key,
    );
    automaticCommands.value = data.automatic_commands || [];
    shortcutWarnings.value = data.shortcut_warnings || [];
    serverBaseline.value.prompt_templates = copy(data.config.prompt_templates);
    snapshot.prompt_templates = saved;
    draft.value.prompt_templates = next;
    savedSnapshot.value = JSON.stringify(snapshot);
    return data;
  }
  async function saveWorkspace(snapshot) {
    const keys = changes.value.filter(here);
    const submitted = copy(draft.value);
    const pick = (obj) =>
      Object.fromEntries(keys.map((key) => [key, obj[key]]));
    const config = pick(submitted);
    const base = pick(serverBaseline.value);
    if (sessionModelsDirty.value) {
      config.session_models = sessionModelsDraft.value;
      base.session_models = savedSessionModels.value;
    }
    const data = await saveSections({
      config,
      base,
      model_renames: Object.fromEntries(logicalRenames.value),
      provider_renames: Object.fromEntries(
        [...renames.value].filter(([, name]) =>
          draft.value.api_providers.some((p) => p.name === name),
        ),
      ),
    });
    const next = mergeConfig(data.config);
    const saved = copy(next);
    // Only unpublished library edits need rebasing. Persisted references
    // and the exact moves that survived conflict resolution come from the server.
    for (const field of ["preset_templates", "personas"]) {
      const before = snapshot.prompt_templates[field];
      const local = submitted.prompt_templates[field];
      if (JSON.stringify(before) === JSON.stringify(local)) continue;
      for (const row of [...before, ...local]) {
        const key = row.model?.toLowerCase();
        if (key && Object.hasOwn(data.model_moves || {}, key))
          row.model = data.model_moves[key];
      }
      next.prompt_templates[field] = local;
      saved.prompt_templates[field] = before;
    }
    applyPayload(data);
    draft.value = next;
    savedSnapshot.value = JSON.stringify(saved);
    return data;
  }
  return {
    schema,
    savedSnapshot,
    draft,
    currentModel,
    availableModels,
    knownSessions,
    sessionModelsDraft,
    savedSessionModels,
    chatProviders,
    draftSessions,
    sessionModelsDirty,
    changes,
    here,
    renameLogical,
    rememberRename,
    automaticCommands,
    saveAutomaticCommand,
    shortcutWarnings,
    applyPayload,
    discardConfig,
    saveLibrary,
    saveWorkspace,
    conflicts,
    logicalRenames,
    renames,
  };
}
