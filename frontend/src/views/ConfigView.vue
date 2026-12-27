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
      <FormField
        kind="select"
        v-if="!library"
        class="mobile-section"
        label="配置分区"
        :model-value="parent(activeSection)"
        :items="
          navigation.flatMap((g) =>
            g.items.map((i) => ({
              title:
                g.title +
                ' · ' +
                i.label +
                (modified.map(parent).includes(i.value) ? ' ●' : ''),
              value: i.value,
            })),
          )
        "
        hide-details
        @update:model-value="selectSection"
      />
      <aside v-if="!library" class="stat-card config-nav">
        <template v-for="group in navigation" :key="group.title">
          <div class="config-nav__title">{{ group.title }}</div>
          <button
            v-for="item in group.items"
            :key="item.value"
            type="button"
            class="config-nav__item"
            :class="{
              'config-nav__item--active': parent(activeSection) === item.value,
            }"
            @click="selectSection(item.value)"
          >
            <v-icon :icon="item.icon" size="19" />
            <span class="config-nav__label">{{ item.label }}</span>
            <span
              v-if="saveError && parent(errorSection) === item.value"
              class="text-error"
              aria-label="校验失败"
              >!</span
            >
            <span
              v-else-if="modified.map(parent).includes(item.value)"
              class="draft-dot"
              aria-label="未保存"
              >●</span
            >
            <span v-if="item.badge !== null" class="config-nav__badge">
              {{ item.badge }}
            </span>
          </button>
        </template>
      </aside>

      <!-- Main Config Content -->
      <div class="config-main" :inert="saving">
        <v-tabs
          v-if="library"
          :model-value="library"
          color="primary"
          @update:model-value="emit('configure', $event)"
        >
          <v-tab value="preset" prepend-icon="$layers">预设 · {{draft.prompt_templates.preset_templates.length}}</v-tab
          ><v-tab value="persona" prepend-icon="$users">人设 · {{draft.prompt_templates.personas.length}}</v-tab></v-tabs
        >
        <SaveBar
          :scope="scope"
          :busy="saving"
          :changes="changeLabels"
          @save="saveConfig"
          @discard="discardChanges"
        >
          <p class="text-medium-emphasis mb-2">
            共 {{ previewChanges.length }} 项变更
          </p>
          <div v-for="group in changeGroups" :key="group.name" class="mb-5">
            <h3 class="text-subtitle-1 font-weight-bold text-primary">
              {{ group.name }}
            </h3>
            <div
              v-for="(row, index) in group.rows"
              :key="index"
              class="py-3 border-b"
              style="overflow-wrap: anywhere"
            >
              <strong>{{ row.label }}</strong>
              <div v-if="row.before === row.after" class="text-medium-emphasis">
                已更新
              </div>
              <div v-else class="d-flex flex-wrap align-center ga-2 mt-1">
                <span v-if="row.before !== '未设置'" class="text-error">{{
                  row.before
                }}</span>
                <span v-if="row.after === '未设置'">已移除</span>
                <template v-else
                  ><span>{{ row.before === "未设置" ? "新增" : "→" }}</span
                  ><span class="text-success">{{ row.after }}</span></template
                >
              </div>
            </div>
          </div>
        </SaveBar>
        <v-alert
          v-if="saveError"
          type="error"
          variant="tonal"
          closable
          @click:close="saveError = ''"
          >{{ saveError }}</v-alert
        >
        <v-alert
          v-if="!library && logicalRenames.size"
          type="info"
          variant="tonal"
        >
          <div v-for="[before, after] in logicalRenames" :key="before">
            逻辑模型改名 · {{ before }} → {{ after }}
          </div>
        </v-alert>
        <v-alert v-if="!library && renames.size" type="info" variant="tonal">
          <div v-for="[oldName, newName] in renames" :key="oldName">
            {{ oldName }} → {{ newName }} ·
            {{
              Object.values(sessionModelsDraft).filter((m) =>
                String(m || "").startsWith(oldName + "/"),
              ).length
            }}
            个会话绑定
          </div>
          保存时将同步迁移同名模型的全局默认、模板、路由和会话绑定。仍被引用的模型无法删除。
        </v-alert>
        <v-btn
          v-if="!library && activeSection === 'shortcuts' && returnPage"
          variant="text"
          prepend-icon="$arrowLeft"
          @click="
            jump(returnPage);
            returnPage = '';
          "
          >返回来源页</v-btn
        >
        <TemplatesPanel
          v-show="library"
          :kind="library || lastLibrary"
          ref="templates"
          :model-value="draft.prompt_templates"
          :config="draft"
          :models="templateModels"
          :busy="saving"
          :persist="stageTemplates"
          @shortcut="addShortcut"
          @generate="useTemplate"
        />
        <div v-show="!library" class="cfg-stack">
          <ProvidersPanel
            ref="providerPanel"
            :references="references(draft, draftSessions)"
            @jump="jump"
            @rename="rememberRename"
            @models="openModels"
            v-show="activeSection === 'providers'"
            v-model="draft.api_providers"
            :schema="schema"
          />

          <ModelsPanel
            ref="modelsPanel"
            v-show="activeSection === 'models'"
            :config="draft"
            :sessions="draftSessions"
            :initial-provider="modelFilter"
            @providers="selectSection('providers')"
            @jump="jump"
            @rename="renameLogical"
          />
          <v-tabs
            v-if="subpages[parent(activeSection)]"
            color="primary"
            :model-value="activeSection"
            @update:model-value="selectSection"
          >
            <v-tab
              v-for="(label, key) in subpages[parent(activeSection)]"
              :key="key"
              :value="key"
              >{{ label }}</v-tab
            >
          </v-tabs>
          <RoutingPanel
            :sessions="draftSessions"
            v-if="parent(activeSection) === 'routing'"
            :page="activeSection"
            :config="draft"
            @jump="jump"
          />
          <SessionModelsPanel
            v-else-if="activeSection === 'sessions'"
            :config="draft"
            :session-models="sessionModelsDraft"
            :known-sessions="knownSessions"
            :choices="modelOptions(draft)"
            :current-model="draft.generation.model || currentModel"
            @update:session-models="sessionModelsDraft = $event"
            @sessions-updated="handleSessionsUpdated"
          />

          <ToolsConfigPanel
            v-else-if="parent(activeSection) === 'tools'"
            :section="activeSection"
            :config="draft"
          />
          <GenerationConfigPanel
            v-else-if="activeSection === 'generation'"
            :config="draft"
          />
          <LimitsSafetyPanel
            v-else-if="['limits', 'safety'].includes(activeSection)"
            :section="activeSection"
            :config="draft"
            :known-sessions="knownSessions"
            :chat-providers="chatProviders"
          />
          <RuntimePersistencePanel
            v-else-if="['runtime', 'tools_history'].includes(activeSection)"
            :section="activeSection"
            :config="draft"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import {
  computed,
  provide,
  inject,
  onMounted,
  onBeforeUnmount,
  ref,
  watch,
} from "vue";
import SaveBar from "../components/common/SaveBar.vue";
import {
  copy,
  draftSections,
  libraryKey,
  mergeLibrary,
} from "../composables/configDraft.mjs";
import { apiGet } from "../api";
import { t } from "../i18n";
import ConflictDialog from "../components/config/ConflictDialog.vue";
import { shortcutDraft } from "../components/config/commands.mjs";
import { validateConfig } from "../composables/validateConfig.mjs";
import { summarize } from "../components/config/merge.mjs";
import { useConfigSave } from "../composables/useConfigSave.js";
import ToolsConfigPanel from "../components/config/ToolsConfigPanel.vue";
import GenerationConfigPanel from "../components/config/GenerationConfigPanel.vue";
import LimitsSafetyPanel from "../components/config/LimitsSafetyPanel.vue";
import RuntimePersistencePanel from "../components/config/RuntimePersistencePanel.vue";
import ModelsPanel from "../components/config/ModelsPanel.vue";
import RoutingPanel from "../components/config/RoutingPanel.vue";
import {
  DEFAULT_NON_RETRYABLE_KEYWORDS,
  FAILURE_KINDS,
} from "../constants/options.mjs";
import {
  modelGroups,
  modelOptions,
  references,
} from "../composables/modelCatalog.mjs";
import ProvidersPanel from "../components/config/ProvidersPanel.vue";
import SessionModelsPanel from "../components/config/SessionModelsPanel.vue";
import TemplatesPanel from "../components/config/TemplatesPanel.vue";

const props = defineProps({
  workspace: { type: String, default: "config" },
  refreshKey: { type: Number, default: 0 },
});

const emit = defineEmits(["config-saved", "generate", "configure"]);
const notify = inject("notify", () => {});

const library = computed(() =>
  ["preset", "persona"].includes(props.workspace) ? props.workspace : "",
);
const lastLibrary = ref(props.workspace === "persona" ? "persona" : "preset");
watch(
  library,
  (value) => {
    if (value) lastLibrary.value = value;
  },
  { immediate: true },
);
const parent = (k) =>
  ({ auto: "routing", retry: "routing", shortcuts: "tools" })[k] || k;
const subpages = {
  routing: { routing: "模型路由", retry: "重试与回退" },
  tools: { tools: "LLM 工具", shortcuts: "快捷指令" },
};
const activeSection = ref("providers");
const loading = ref(false);
const saving = ref(false);
const loaded = ref(false);
const errorMessage = ref("");

const schema = ref({});
const savedSnapshot = ref("");
const serverBaseline = ref({});
const draft = ref(createEmptyConfig());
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
      retry_interval_ms: 0,
      retry_errors: ["limit", "network", "server", "other"],
      max_retry_attempts: 3,
      debug_request_logging: false,
      show_user_error_details: false,
      non_retryable_status_codes: [400, 401, 403, 404, 405, 422],
      non_retryable_error_keywords: [...DEFAULT_NON_RETRYABLE_KEYWORDS],
      max_concurrent_tasks: 3,
      max_running_generation_tasks: 1,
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
      routes: {},
      max_attempts: 0,
      model_failures: FAILURE_KINDS.map((f) => f.value),
      failures: FAILURE_KINDS.map((f) => f.value),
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
const previewChanges = computed(() => {
  if (!loaded.value) return [];
  const saved = JSON.parse(savedSnapshot.value);
  const pick = (value) =>
    library.value
      ? {
          [libraryKey(library.value)]:
            value.prompt_templates[libraryKey(library.value)],
        }
      : Object.fromEntries(
          changes.value.filter(here).map((key) => [key, value[key]]),
        );
  const next = pick(draft.value);
  const before = pick(saved);
  if (!library.value && providerPanel.value?.dirty) {
    before.api_providers = saved.api_providers;
    next.api_providers = providerPanel.value.preview;
  }
  if (!library.value && sessionModelsDirty.value) {
    before.session_models = savedSessionModels.value;
    next.session_models = sessionModelsDraft.value;
  }
  return summarize(before, next);
});
const changeGroups = computed(() => {
  const groups = new Map();
  for (const row of previewChanges.value) {
    const parts = row.label.split(" / ");
    const label = parts.pop(),
      name = parts.join(" · ") || scope.value;
    if (!groups.has(name)) groups.set(name, { name, rows: [] });
    groups.get(name).rows.push({ ...row, label });
  }
  return [...groups.values()];
});
const saveError = ref("");
const scope = computed(
  () => ({ preset: "预设", persona: "人设" })[library.value] || "配置",
);
const modified = computed(() => {
  if (!loaded.value) return [];
  const result = draftSections(JSON.parse(savedSnapshot.value), draft.value);
  if (providerPanel.value?.dirty && !result.includes("providers"))
    result.push("providers");
  if (sessionModelsDirty.value && !result.includes("sessions"))
    result.push("sessions");
  return result;
});
const changeLabels = computed(() => {
  if (!loaded.value) return [];
  if (library.value) {
    const k = libraryKey(library.value);
    return JSON.stringify(draft.value.prompt_templates[k]) ===
      JSON.stringify(JSON.parse(savedSnapshot.value).prompt_templates[k])
      ? []
      : [scope.value];
  }
  const activeParents = new Set(modified.value.map(parent));
  return sections.value
    .filter((s) => activeParents.has(s.value))
    .map((s) => s.label);
});
const hasDraft = computed(() =>
  Boolean(
    templates.value?.editing ||
      saving.value ||
      providerPanel.value?.dirty ||
      sessionModelsDirty.value ||
      changes.value.length,
  ),
);

const templateModels = computed(() =>
  modelOptions(draft.value)
    .filter((o) => !o.props?.disabled)
    .map((o) => o.value),
);
const returnPage = ref("");
function useTemplate(entry) {
  const key = libraryKey(entry.kind);
  const saved = JSON.parse(savedSnapshot.value).prompt_templates[key];
  const match = (rows) =>
    rows.find((row) => row[entry.kind + "_name"] === entry.name);
  if (
    !match(saved) ||
    JSON.stringify(match(saved)) !==
      JSON.stringify(match(draft.value.prompt_templates[key]))
  ) {
    notify("请先保存该模板，再带入生成", "warning");
    return;
  }
  emit("generate", entry);
}
function addShortcut(parameters) {
  returnPage.value = library.value || activeSection.value;
  selectSection("shortcuts");
  if (activeSection.value !== "shortcuts") return;
  draft.value.shortcuts.unshift(shortcutDraft({ parameters }));
  emit("configure");
}
provide("addShortcut", addShortcut);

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

const navigation = computed(() =>
  [
    ["模型接入", "providers", "models", "routing"],
    ["生成与交互", "generation", "tools"],
    ["权限与安全", "sessions", "limits", "safety"],
    ["运行维护", "runtime", "tools_history"],
  ].map(([title, ...keys]) => ({
    title,
    items: keys.map((key) => sections.value.find((s) => s.value === key)),
  })),
);
const errorSection = ref("");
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
  draft.value.generation.model = move(draft.value.generation.model);
  const routing = draft.value.model_routing;
  for (const r of Object.values(routing.routes)) {
    if (r.fallback) r.fallback = move(r.fallback);
    for (const { settings: s } of r.nodes) {
      if (s?.model) s.model = move(s.model);
      if (s?.models) s.models = s.models.map(move);
    }
  }
  routing.fallback_models = routing.fallback_models.map(move);
  const nextFallbacks = {};
  for (const [key, chain] of Object.entries(routing.model_fallbacks)) {
    nextFallbacks[move(key)] = chain.map(move);
  }
  routing.model_fallbacks = nextFallbacks;
  for (const command of draft.value.shortcuts) {
    if (command.parameters?.model?.toLowerCase() === from.toLowerCase()) {
      command.parameters.model = to;
    }
  }
  for (const [umo, model] of Object.entries(sessionModelsDraft.value)) {
    if (model?.toLowerCase() === from.toLowerCase()) {
      sessionModelsDraft.value[umo] = to;
    }
  }
}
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
  logicalRenames.value.clear();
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

const modelsPanel = ref(null);
const modelFilter = ref("");
function jump(page) {
  if (["preset", "persona"].includes(page)) emit("configure", page);
  else selectSection(page);
}
function openModels(name) {
  selectSection("models");
  modelFilter.value = name;
}
function selectSection(section) {
  if (section === "auto") section = "routing";
  modelFilter.value = "";
  if (section === activeSection.value) return;
  if (providerPanel.value?.dirty && !providerPanel.value.saveEditor()) return;
  if (section === "models") modelsPanel.value?.list();
  activeSection.value = section;
  document.querySelector(".config-main")?.scrollIntoView({block:"start"});
}

function discardChanges() {
  if (!savedSnapshot.value) {
    return;
  }
  saveError.value = "";
  if (library.value) {
    const key = libraryKey(library.value);
    draft.value.prompt_templates[key] = JSON.parse(
      savedSnapshot.value,
    ).prompt_templates[key];
    return;
  }
  renames.value.clear();
  logicalRenames.value.clear();
  providerPanel.value?.closeEditor();
  const snapshot = JSON.parse(savedSnapshot.value);
  for (const key of changes.value.filter(here))
    draft.value[key] = snapshot[key];
  sessionModelsDraft.value = copy(savedSessionModels.value);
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
const saveSections = useConfigSave(conflicts, mergeConfig);

function stageTemplates(value) {
  if (saving.value) return false;
  draft.value.prompt_templates = value;
  return true;
}

async function saveConfig() {
  if (saving.value) return;
  saveError.value = "";
  const kind = library.value;
  if (
    !kind &&
    providerPanel.value?.dirty &&
    !providerPanel.value.saveEditor()
  ) {
    activeSection.value = "providers";
    return;
  }
  saving.value = true;
  try {
    const snapshot = JSON.parse(savedSnapshot.value);
    if (kind) {
      const key = libraryKey(kind);
      const known = new Set(modelOptions(snapshot).map((o) => o.value));
      if (
        draft.value.prompt_templates[key].some(
          (row) =>
            row.model &&
            !known.has(row.model) &&
            templateModels.value.includes(row.model),
        )
      ) {
        notify("该模型还未生效，请先保存配置", "warning");
        emit("configure", "config");
        selectSection("models");
        return;
      }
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
      snapshot.prompt_templates = saved;
      draft.value.prompt_templates = next;
      savedSnapshot.value = JSON.stringify(snapshot);
      notify(
        data.reloaded
          ? "已加载服务器版本"
          : kind === "preset"
            ? "预设已保存"
            : "人设已保存",
      );
      emit("config-saved");
      return;
    }
    if (!library.value) {
      validateConfig(draft.value);
    }
    for (const [kind, param] of [
      ["preset", "presets"],
      ["persona", "personas"],
    ]) {
      const key = libraryKey(kind);
      const saved = new Set(
        snapshot.prompt_templates[key].map((row) => row[kind + "_name"]),
      );
      const names = new Set(
        draft.value.prompt_templates[key].map((row) => row[kind + "_name"]),
      );
      if (
        draft.value.shortcuts.some((row) =>
          row.parameters?.[param]?.some((n) => !saved.has(n) && names.has(n)),
        )
      ) {
        notify("快捷指令引用了未保存的模板，请先保存模板", "warning");
        emit("configure", kind);
        return;
      }
    }
    const keys = changes.value.filter(here);
    const submitted = copy(draft.value);
    const pick = (obj) =>
      Object.fromEntries(keys.map((key) => [key, obj[key]]));
    const data = await saveSections({
      config: pick(draft.value),
      base: pick(serverBaseline.value),
      session_models: sessionModelsDirty.value
        ? sessionModelsDraft.value
        : undefined,
      model_renames: Object.fromEntries(logicalRenames.value),
      provider_renames: Object.fromEntries(
        [...renames.value].filter(([, name]) =>
          draft.value.api_providers.some((p) => p.name === name),
        ),
      ),
    });
    if (!data.reloaded) {
      const hadRename =
        logicalRenames.value.size > 0 || renames.value.size > 0;
      for (const templates of [
        draft.value.prompt_templates,
        snapshot.prompt_templates,
      ]) {
        for (const row of [
          ...templates.preset_templates,
          ...templates.personas,
        ]) {
          if (!row.model) continue;
          const renamed = [...logicalRenames.value].find(
            ([old]) => old.toLowerCase() === row.model.toLowerCase(),
          );
          if (renamed) row.model = renamed[1];
          else
            for (const [old, name] of renames.value) {
              if (row.model.toLowerCase().startsWith(old.toLowerCase() + "/")) {
                row.model = name + row.model.slice(old.length);
                break;
              }
            }
        }
      }
      if (hadRename && serverBaseline.value.prompt_templates) {
        serverBaseline.value.prompt_templates = copy(
          data.config.prompt_templates,
        );
      }
      submitted.prompt_templates = copy(draft.value.prompt_templates);
    }
    logicalRenames.value.clear();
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
    const raw = copy(data.config);
    for (const key of changes.value) {
      if (!keys.includes(key)) raw[key] = serverBaseline.value[key];
    }
    serverBaseline.value = raw;
    draft.value = next;
    savedSnapshot.value = JSON.stringify(saved);
    availableModels.value = data.available_models || [];
    currentModel.value = data.current_model || "";
    knownSessions.value = data.known_sessions || [];
    sessionModelsDraft.value = copy(data.session_models || {});
    savedSessionModels.value = copy(data.session_models || {});
    notify(
      data.reloaded
        ? "已加载服务器版本"
        : t("config.saved", "配置已保存并热生效"),
    );
    emit("config-saved");
  } catch (error) {
    saveError.value = error?.message || "保存失败，已保留草稿";
    if (/快捷指令/.test(saveError.value)) activeSection.value = "shortcuts";
    else if (/自动路由/.test(saveError.value)) activeSection.value = "routing";
    else if (/模型|渠道/.test(saveError.value)) activeSection.value = "models";
    else if (/供应商/.test(saveError.value)) activeSection.value = "providers";
    errorSection.value = activeSection.value;
    notify(saveError.value, "error");
  } finally {
    saving.value = false;
  }
}

function handleSessionsUpdated(result) {
  if (Array.isArray(result?.known_sessions)) {
    knownSessions.value = result.known_sessions;
  }
}

defineExpose({ selectSection });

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
  max-height: calc(100dvh - 32px);
  overflow: auto;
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
  scroll-margin-top:85px;
}

.mobile-section {
  display: none;
}
.draft-dot {
  color: rgb(var(--v-theme-primary));
  font-size: 10px;
}

@media (max-width: 640px) {
  .config-layout .config-nav {
    display: none;
  }
  .mobile-section {
    display: block;
  }
  .config-layout,
  .config-main {
    gap: 12px;
  }
}
@media (max-width: 920px) {
  .config-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .config-nav {
    position: static;
    max-height: none;
    flex-direction: row;
    flex-wrap: wrap;
  }

  .config-nav__title {
    display: none;
  }

  .config-nav__item {
    width: auto;
  }
}
</style>
