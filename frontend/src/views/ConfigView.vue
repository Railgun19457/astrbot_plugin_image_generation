<template>
  <div class="config-page">
    <ConflictDialog ref="conflicts" />
    <div v-if="loading && !loaded" class="loading-wrap">
      <v-progress-circular indeterminate color="primary" />
    </div>

    <v-alert
      v-else-if="errorMessage && !loaded"
      type="error"
      variant="tonal"
      rounded="lg"
      :text="errorMessage"
    />

    <div v-else :class="{ 'config-layout': !library }">
      <!-- Left Navigation Rail -->
      <aside v-if="!library" class="stat-card config-nav">
        <div class="config-nav__title">
          {{ t("config.title", "插件配置") }}
        </div>
        <button
          v-for="item in sections"
          :key="item.value"
          type="button"
          class="config-nav__item"
          :class="{ 'config-nav__item--active': activeSection === item.value }"
          @click="selectSection(item.value)"
        >
          <v-icon :icon="item.icon" size="19" />
          <span class="config-nav__label">{{ item.label }}</span>
          <span v-if="modified.includes(item.value)" class="draft-dot" aria-label="未保存">●</span>
          <span v-if="item.badge !== null" class="config-nav__badge">
            {{ item.badge }}
          </span>
        </button>
      </aside>

      <!-- Main Config Content -->
      <div class="config-main" :inert="saving">
        <SaveBar :scope="scope" :busy="saving" :changes="changeLabels"
          @save="saveConfig" @discard="discardChanges">
          <p v-if="!library && providerPanel?.dirty">包含正在编辑的供应商</p>
        </SaveBar>
        <v-alert v-if="!library && activeSection==='sessions'" type="info" variant="tonal" density="compact">会话绑定与名单操作立即生效</v-alert>
        <v-alert v-if="saveError" type="error" variant="tonal" closable @click:close="saveError=''">{{saveError}}</v-alert>
        <v-alert v-if="!library && renames.size" type="info" variant="tonal">
          <div v-for="[oldName, newName] in renames" :key="oldName">
            {{ oldName }} → {{ newName }} ·
            {{
              knownSessions.filter((s) =>
                s.session_model?.startsWith(oldName + "/"),
              ).length
            }}
            个会话绑定
          </div>
          保存时将同步迁移同名模型的全局默认、模板、路由和会话绑定。仍被引用的模型无法删除。
        </v-alert>
        <TemplatesPanel
          v-show="library"
          :kind="library || 'preset'"
          ref="templates"
          :model-value="draft.prompt_templates"
          :config="draft"
          :models="templateModels"
          :busy="saving"
          :persist="stageTemplates"
          @shortcut="addShortcut"
          @generate="emit('generate', $event)"
        />
        <div v-show="!library">
          <ProvidersPanel
            ref="providerPanel"
            @rename="rememberRename"
            @models="openModels"
            v-show="activeSection === 'providers'"
            v-model="draft.api_providers"
            :schema="schema"
          />

          <ModelsPanel v-if="activeSection==='models'" :config="draft" :sessions="knownSessions"
            :initial-provider="modelFilter" @providers="selectSection('providers')" @jump="jump" />
          <RoutingPanel v-else-if="activeSection==='routing'" :config="draft" />
          <SessionModelsPanel
            v-else-if="activeSection === 'sessions'"
            :known-sessions="knownSessions"
            :available-models="availableModels"
            :current-model="currentModel"
            @sessions-updated="handleSessionsUpdated"
            @global-model-switched="handleGlobalModelSwitched"
          />

          <GeneralConfigPanel
            v-else-if="activeSection !== 'providers'"
            :section="activeSection"
            :config="draft"
            :available-models="draftAvailableModels"
            :known-sessions="knownSessions"
            :chat-providers="chatProviders"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, provide, inject, onMounted, onBeforeUnmount, ref, watch } from "vue";
import SaveBar from "../components/common/SaveBar.vue";
import { copy, draftSections, libraryKey, mergeLibrary } from "../composables/configDraft.mjs";
import { apiGet, apiPost } from "../api";
import { t } from "../i18n";
import ConflictDialog from "../components/config/ConflictDialog.vue";
import { shortcutDraft } from "../components/config/commands.mjs";
import { review } from "../components/config/merge.mjs";
import GeneralConfigPanel from "../components/config/GeneralConfigPanel.vue";
import ModelsPanel from "../components/config/ModelsPanel.vue";
import RoutingPanel from "../components/config/RoutingPanel.vue";
import {modelGroups, modelOptions} from "../composables/modelCatalog.mjs";
import ProvidersPanel from "../components/config/ProvidersPanel.vue";
import SessionModelsPanel from "../components/config/SessionModelsPanel.vue";
import TemplatesPanel from "../components/config/TemplatesPanel.vue";

const props = defineProps({
  workspace: { type: String, default: "config" },
  refreshKey: { type: Number, default: 0 },
});

const emit = defineEmits(["config-saved", "generate","configure"]);
const notify = inject("notify", () => {});

const library = computed(() =>
  ["preset", "persona"].includes(props.workspace) ? props.workspace : "",
);
const activeSection = ref("providers");
const loading = ref(false);
const saving = ref(false);
const loaded = ref(false);
const errorMessage = ref("");

const schema = ref({});
const savedSnapshot = ref("");
const draft = ref(createEmptyConfig());
const currentModel = ref("");
const availableModels = ref([]);
const knownSessions = ref([]);
const chatProviders = ref([]);

function createEmptyConfig() {
  return {
    models: {},
    shortcuts: [],
    enable_llm_tool: ["生图工具", "预设查询工具", "生图任务工具"],
    api_providers: [],
    generation: {
      agent_delivery: true,
      model: "",
      default_image_count: 1,
      max_image_count: 10,
      max_images_per_message: 5,
      default_aspect_ratio: "不指定",
      default_resolution: "不指定",
      result_info_items: ["用量"],
      start_task_message_template: "",
    },
    generation_runtime: {
      timeout: 180,
      max_retry_attempts: 3,
      debug_request_logging: false,
      show_user_error_details: false,
      non_retryable_status_codes: [400, 401, 403, 404, 405, 422],
      non_retryable_error_keywords: [],
      max_concurrent_tasks: 3,
      max_running_generation_tasks: 3,
      max_queued_generation_tasks: 20,
    },
    user_limits: {
      umo_blacklist: [],
      admin_bypass_limits: true,
      umo_whitelist: [],
      blacklist_block_message: "",
      rate_limit_seconds: 0,
      max_image_size_mb: 10,
      enable_group_daily_limit: false,
      group_daily_limit_count: 10,
      enable_user_daily_limit: false,
      share_user_daily_limit_across_sessions: false,
      user_daily_limit_count: 10,
    },
    safety_audit: {
      umo_whitelist: [],
      prompt_audit: {
        blocked_words: [],
        enable_ai_audit: false,
        ai_provider_id: "",
        max_retry_attempts: 3,
        ai_prompt: "",
      },
      image_audit: {
        enable_ai_audit: false,
        ai_provider_id: "",
        max_retry_attempts: 3,
        ai_prompt: "",
      },
    },
    prompt_templates: {
      preset_templates: [],
      personas: [],
    },
    generation_task_history: {
      enable_generation_task_history: true,
      generation_task_history_limit: 1000,
      generation_task_history_retention_days: 0,
      persist_generated_images: true,
      persisted_image_limit: 0,
      resume_tasks_on_reload: false,
      resume_task_max_age_minutes: 60,
    },
    model_routing: {
      auto_route: false,
      prefer_session: true,
      enable_cross_channel_retry: false,
      enable_fallback_models: false,
      fallback_models: [],
      model_order: [],
      model_fallbacks: {},
    },
  };
}

function mergeConfig(raw) {
  const base = createEmptyConfig();
  const src = raw && typeof raw === "object" ? raw : {};
  return {
    ...base,
    ...src,
    shortcuts: (src.shortcuts || []).map(shortcutDraft),
    generation: { ...base.generation, ...(src.generation || {}) },
    generation_runtime: {
      ...base.generation_runtime,
      ...(src.generation_runtime || {}),
    },
    user_limits: { ...base.user_limits, ...(src.user_limits || {}) },
    safety_audit: {
      ...base.safety_audit,
      ...(src.safety_audit || {}),
      prompt_audit: {
        ...base.safety_audit.prompt_audit,
        ...(src.safety_audit?.prompt_audit || {}),
      },
      image_audit: {
        ...base.safety_audit.image_audit,
        ...(src.safety_audit?.image_audit || {}),
      },
    },
    prompt_templates: {
      ...base.prompt_templates,
      ...(src.prompt_templates || {}),
    },
    generation_task_history: {
      ...base.generation_task_history,
      ...(src.generation_task_history || {}),
    },
    model_routing: {
      ...base.model_routing,
      ...(src.model_routing || {}),
    },
  };
}

const templates = ref(null);
const providerPanel = ref(null);
const changes = computed(() => {
  if (!loaded.value) return [];
  const snapshot = JSON.parse(savedSnapshot.value);
  return Object.keys(draft.value).filter(
    (key) => JSON.stringify(snapshot[key]) !== JSON.stringify(draft.value[key]),
  );
});
const here = (key) => (key === "prompt_templates") === Boolean(library.value);
const saveError = ref("");
const scope = computed(() => ({preset:"预设",persona:"人设"})[library.value] || "配置");
const modified = computed(() => {
  if (!loaded.value) return [];
  const result = draftSections(JSON.parse(savedSnapshot.value),draft.value);
  if (providerPanel.value?.dirty && !result.includes("providers")) result.push("providers");
  return result;
});
const changeLabels = computed(() => {
  if (!loaded.value) return [];
  if (library.value) {
    const k = libraryKey(library.value);
    return JSON.stringify(draft.value.prompt_templates[k]) === JSON.stringify(JSON.parse(savedSnapshot.value).prompt_templates[k]) ? [] : [scope.value];
  }
  return sections.value.filter(s=>modified.value.includes(s.value)).map(s=>s.label);
});
const hasDraft = computed(() =>
  Boolean(
    templates.value?.editing ||
      saving.value ||
      providerPanel.value?.dirty ||
      changes.value.length,
  ),
);

const templateModels = computed(()=>modelOptions(draft.value).map(o=>o.value));
function addShortcut(parameters) {
  selectSection("tools");
  if(activeSection.value!=="tools") return;
  draft.value.shortcuts.unshift(shortcutDraft({ parameters }));
  emit("configure");
}
provide("addShortcut",addShortcut);

const draftAvailableModels = computed(() => {
  const natural = [];
  const seen = new Set();
  for (const provider of draft.value.api_providers || []) {
    const providerName = String(provider?.name || "").trim();
    for (const model of provider?.available_models || []) {
      const m = String(model || "").trim();
      if (!m) {
        continue;
      }
      const key = providerName ? `${providerName}/${m}` : m;
      if (!seen.has(key)) {
        seen.add(key);
        natural.push(key);
      }
    }
  }
  if (!natural.length) {
    return availableModels.value;
  }
  const order = draft.value.model_routing?.model_order || [];
  if (!order.length) {
    return natural;
  }
  const ordered = [];
  const placed = new Set();
  for (const key of order) {
    if (seen.has(key) && !placed.has(key)) {
      placed.add(key);
      ordered.push(key);
    }
  }
  for (const key of natural) {
    if (!placed.has(key)) {
      ordered.push(key);
    }
  }
  return ordered;
});

const sections = computed(() => [
  {
    value: "providers",
    label: t("config.nav.providers", "图像供应商"),
    icon: "$layers",
    badge: draft.value.api_providers?.length || 0,
  },
  {
    value: "models",
    label: t("config.nav.models", "模型管理"),
    icon: "$swap",
    badge: modelGroups(draft.value).length || null,
  },
  {
    value: "routing",
    label: "路由与回退",
    icon: "$fallback",
    badge: null,
  },
  {
    value: "sessions",
    label: t("config.nav.sessions", "会话管理"),
    icon: "$chat",
    badge: knownSessions.value.length || null,
  },
  {
    value: "limits",
    label: t("config.nav.limits", "使用限制"),
    icon: "$users",
    badge: null,
  },
  {
    value: "tools",
    label: "指令与 LLM 工具",
    icon: "$tools",
    badge: null,
  },
  {
    value: "generation",
    label: "生成与结果",
    icon: "$image",
    badge: null,
  },
  {
    value: "safety",
    label: t("config.nav.safety", "安全审核"),
    icon: "$shield",
    badge: null,
  },
  {
    value: "runtime",
    label: t("config.nav.runtime", "运行控制"),
    icon: "$tune",
    badge: null,
  },
  {
    value: "tools_history",
    label: t("config.nav.toolsHistory", "恢复与持久化"),
    icon: "$history",
    badge: null,
  },
]);

const renames = ref(new Map());
function rememberRename(from, to) {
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
  schema.value = data.schema || {};
  const merged = mergeConfig(data.config);
  draft.value = merged;
  savedSnapshot.value = JSON.stringify(merged);
  currentModel.value = data.current_model || "";
  availableModels.value = data.available_models || [];
  knownSessions.value = data.known_sessions || [];
  chatProviders.value = data.chat_providers || [];
  loaded.value = true;
}

async function loadConfig() {
  loading.value = true;
  errorMessage.value = "";
  try {
    const data = await apiGet("page/config");
    if (!hasDraft.value) applyPayload(data);
    else notify("已保留未保存的草稿，请保存或还原后刷新", "info");
  } catch (error) {
    errorMessage.value = error?.message || t("error.generic", "操作失败");
  } finally {
    loading.value = false;
  }
}

const modelFilter = ref("");
function jump(page) {
  if (["preset","persona"].includes(page)) emit("configure", page);
  else selectSection(page);
}
function openModels(name) {
  selectSection("models");
  modelFilter.value = name;
}
function selectSection(section) {
  modelFilter.value = "";
  if (section === activeSection.value) return;
  if (providerPanel.value?.dirty) providerPanel.value.saveEditor(true);
  activeSection.value = section;
}

function discardChanges() {
  if (!savedSnapshot.value) {
    return;
  }
  saveError.value = "";
  if (library.value) {
    const key = libraryKey(library.value);
    draft.value.prompt_templates[key] = JSON.parse(savedSnapshot.value).prompt_templates[key];
    return;
  }
  renames.value.clear();
  providerPanel.value?.closeEditor();
  const snapshot = JSON.parse(savedSnapshot.value);
  for (const key of changes.value.filter(here))
    draft.value[key] = snapshot[key];
  notify(t("config.discarded", "已还原未保存的修改"), "info");
}

function guardUnload(event) {
  if (!hasDraft.value) return;
  event.preventDefault();
  event.returnValue = "";
}
onMounted(() => window.addEventListener("beforeunload", guardUnload));
onBeforeUnmount(() => window.removeEventListener("beforeunload", guardUnload));

const conflicts = ref(null);
async function saveSections(payload) {
  let body = JSON.parse(
    JSON.stringify({ ...payload, resolve_conflicts: true }),
  );
  while (true) {
    const result = await apiPost("page/config/save", body);
    if (!result.conflict) return result;
    const latest = mergeConfig(result.config);
    const base = Object.fromEntries(
      Object.keys(body.base).map((key) => [key, latest[key]]),
    );
    const args = [body.base, body.config, base];
    const choices = await conflicts.value.ask(review(...args).rows);
    if (!choices) throw Error("未保存，已保留草稿");
    const config = review(...args, choices).result;
    const names = new Set(config.api_providers?.map((p) => p.name));
    const provider_renames = Object.fromEntries(
      Object.entries(body.provider_renames || {}).filter(
        ([old, name]) => !names.has(old) && names.has(name),
      ),
    );
    body = { ...body, base, config, provider_renames };
  }
}

function stageTemplates(value) {
  if (saving.value) return false;
  draft.value.prompt_templates = value;
  return true;
}

async function saveConfig() {
  if (saving.value) return;
  saveError.value = "";
  const kind = library.value;
  if (!kind && providerPanel.value?.dirty && !providerPanel.value.saveEditor()) {
    activeSection.value = "providers";
    return;
  }
  saving.value = true;
  try {
    const snapshot = JSON.parse(savedSnapshot.value);
    if (kind) {
      const key = libraryKey(kind);
      const base = snapshot.prompt_templates;
      const data = await saveSections({
        base: {prompt_templates:base},
        config: {prompt_templates:{...base,[key]:draft.value.prompt_templates[key]}},
      });
      const {next,saved} = mergeLibrary(base,draft.value.prompt_templates,mergeConfig(data.config).prompt_templates,key);
      snapshot.prompt_templates = saved;
      draft.value.prompt_templates = next;
      savedSnapshot.value = JSON.stringify(snapshot);
      notify(kind === "preset" ? "预设已保存" : "人设已保存");
      emit("config-saved");
      return;
    }
    if (!library.value) {
      for (const provider of draft.value.api_providers) {
        for (const [model, row] of Object.entries(
          provider.model_profiles || {},
        )) {
          if (typeof row.parameters === "string")
            throw Error(model + " 的扩展参数应为 JSON 对象");
          for (const key of Object.keys(row)) {
            if (row[key] == null || row[key] === "") delete row[key];
          }
        }
      }
    }
    const keys = changes.value.filter(here);
    const submitted = copy(draft.value);
    const pick = (obj) =>
      Object.fromEntries(keys.map((key) => [key, obj[key]]));
    const data = await saveSections({
      config: pick(draft.value),
      base: pick(snapshot),
      provider_renames: Object.fromEntries(
        [...renames.value].filter(([, name]) =>
          draft.value.api_providers.some((p) => p.name === name),
        ),
      ),
    });
    renames.value.clear();
    const next = mergeConfig(data.config);
    const saved = JSON.parse(JSON.stringify(next));
    // Preserve both the draft and its original conflict baseline across workspaces.
    for (const key of changes.value) {
      if (JSON.stringify(submitted[key]) !== JSON.stringify(draft.value[key])) {
        next[key] = draft.value[key];
        continue;
      }
      if (keys.includes(key)) continue;
      next[key] = draft.value[key];
      saved[key] = snapshot[key];
    }
    draft.value = next;
    savedSnapshot.value = JSON.stringify(saved);
    availableModels.value = data.available_models || [];
    currentModel.value = data.current_model || "";
    knownSessions.value = data.known_sessions || [];
    notify(t("config.saved", "配置已保存并热生效"));
    emit("config-saved");
  } catch (error) {
    saveError.value = error?.message || "保存失败，已保留草稿";
    if (/模型|渠道/.test(saveError.value)) activeSection.value = "models";
    else if (/快捷指令/.test(saveError.value)) activeSection.value = "tools";
    else if (/供应商/.test(saveError.value)) activeSection.value = "providers";
    notify(saveError.value, "error");
  } finally {
    saving.value = false;
  }
}

function handleSessionsUpdated(result) {
  if (Array.isArray(result?.known_sessions)) {
    knownSessions.value = result.known_sessions;
  }
  // Keep instant blacklist/whitelist mutations synced with draft & savedSnapshot
  // so toggling access in Session Management does not trigger a false dirty state.
  if (result?.user_limits || result?.safety_audit) {
    const snap = savedSnapshot.value ? JSON.parse(savedSnapshot.value) : null;
    if (result.user_limits) {
      draft.value.user_limits.umo_blacklist = [
        ...(result.user_limits.umo_blacklist || []),
      ];
      draft.value.user_limits.umo_whitelist = [
        ...(result.user_limits.umo_whitelist || []),
      ];
      if (snap?.user_limits) {
        snap.user_limits.umo_blacklist = [
          ...(result.user_limits.umo_blacklist || []),
        ];
        snap.user_limits.umo_whitelist = [
          ...(result.user_limits.umo_whitelist || []),
        ];
      }
    }
    if (result.safety_audit) {
      draft.value.safety_audit.umo_whitelist = [
        ...(result.safety_audit.umo_whitelist || []),
      ];
      if (snap?.safety_audit) {
        snap.safety_audit.umo_whitelist = [
          ...(result.safety_audit.umo_whitelist || []),
        ];
      }
    }
    if (snap) {
      savedSnapshot.value = JSON.stringify(snap);
    }
  }
  emit("config-saved");
}

async function handleGlobalModelSwitched() {
  await loadConfig();
  emit("config-saved");
}

onMounted(loadConfig);
watch(
  () => props.refreshKey,
  () => {
    if (!hasDraft.value) {
      loadConfig();
    }
  },
);
</script>

<style scoped>
.config-layout {
  display: grid;
  grid-template-columns: 244px minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}

.config-nav {
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  position: sticky;
  top: 16px;
}

.config-nav__title {
  font-size: 12.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--stats-subtle);
  padding: 6px 12px 10px;
}

.config-nav__item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  border: 0;
  border-radius: 12px;
  padding: 11px 14px;
  background: transparent;
  color: var(--stats-muted);
  font-family: inherit;
  font-size: 14.5px;
  font-weight: 500;
  cursor: pointer;
  text-align: left;
  transition:
    background-color 0.14s ease,
    color 0.14s ease;
}

.config-nav__item:hover {
  background: rgba(var(--v-theme-on-surface), 0.05);
  color: var(--stats-text);
}

.config-nav__item--active {
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}

.config-nav__label {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.config-nav__badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  height: 22px;
  padding: 0 7px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 650;
  background: rgba(var(--v-theme-on-surface), 0.08);
  color: var(--stats-muted);
}

.config-nav__item--active .config-nav__badge {
  background: rgba(var(--v-theme-primary), 0.18);
  color: rgb(var(--v-theme-primary));
}

.config-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.draft-dot {color:rgb(var(--v-theme-primary));font-size:10px}

@media (max-width: 920px) {
  .config-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .config-nav {
    position: static;
    flex-direction: row;
    flex-wrap: wrap;
  }

  .config-nav__title {
    width: 100%;
    padding-bottom: 2px;
  }

  .config-nav__item {
    width: auto;
  }
}
</style>
