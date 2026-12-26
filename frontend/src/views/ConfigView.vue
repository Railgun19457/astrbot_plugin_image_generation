<template>
  <div class="config-page">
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

    <div v-else class="config-layout">
      <!-- Left Navigation Rail -->
      <aside class="stat-card config-nav">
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
          <span v-if="item.badge !== null" class="config-nav__badge">
            {{ item.badge }}
          </span>
        </button>
      </aside>

      <!-- Main Config Content -->
      <div class="config-main">
        <!-- Sticky Save Bar (Sessions tab applies instantly without needing Save) -->
        <div v-if="activeSection !== 'sessions'" class="stat-card save-bar">
          <div class="save-bar__info">
            <span
              v-if="isDirty"
              class="status-pill status-pill--warning"
            >
              {{ t("config.unsaved", "有未保存的修改") }}
            </span>
            <span v-else class="status-pill status-pill--primary">
              <v-icon icon="$check" size="16" />
              {{ t("config.synced", "配置已同步（热生效，无需重载插件）") }}
            </span>
          </div>
          <div class="save-bar__actions">
            <v-btn
              variant="text"
              rounded="lg"
              prepend-icon="$reset"
              :disabled="!isDirty || saving"
              @click="discardChanges"
            >
              {{ t("config.discard", "还原修改") }}
            </v-btn>
            <v-btn
              color="primary"
              variant="flat"
              rounded="lg"
              prepend-icon="$save"
              :loading="saving"
              :disabled="!isDirty"
              @click="saveConfig"
            >
              {{ t("config.save", "保存并热生效") }}
            </v-btn>
          </div>
        </div>

        <ProvidersPanel
          ref="providerPanel"
          v-if="activeSection === 'providers'"
          v-model="draft.api_providers"
          :schema="schema"
        />

        <ModelManagementPanel
          v-else-if="activeSection === 'models'"
          :config="draft"
          :schema="schema"
        />

        <SessionModelsPanel
          v-else-if="activeSection === 'sessions'"
          :known-sessions="knownSessions"
          :available-models="availableModels"
          :current-model="currentModel"
          @sessions-updated="handleSessionsUpdated"
          @global-model-switched="handleGlobalModelSwitched"
        />

        <TemplatesPanel
          v-else-if="activeSection === 'templates'"
          v-model="draft.prompt_templates"
          :models="draftAvailableModels"
        />

        <GeneralConfigPanel
          v-else
          :section="activeSection"
          :config="draft"
          :available-models="draftAvailableModels"
          :known-sessions="knownSessions"
          :chat-providers="chatProviders"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, inject, onMounted, ref, watch } from "vue";
import { apiGet, apiPost } from "../api";
import { t } from "../i18n";
import GeneralConfigPanel from "../components/config/GeneralConfigPanel.vue";
import ModelManagementPanel from "../components/config/ModelManagementPanel.vue";
import ProvidersPanel from "../components/config/ProvidersPanel.vue";
import SessionModelsPanel from "../components/config/SessionModelsPanel.vue";
import TemplatesPanel from "../components/config/TemplatesPanel.vue";

const props = defineProps({
  refreshKey: { type: Number, default: 0 },
});

const emit = defineEmits(["config-saved"]);
const notify = inject("notify", () => {});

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
    enable_llm_tool: ["生图工具", "预设查询工具", "生图任务工具"],
    api_providers: [],
    generation: {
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
      prompt_body_template_match: [],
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
      model_fallbacks: [],
    },
  };
}

function mergeConfig(raw) {
  const base = createEmptyConfig();
  const src = raw && typeof raw === "object" ? raw : {};
  return {
    ...base,
    ...src,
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

const providerPanel = ref(null);
const isDirty = computed(() => {
  if (!loaded.value) {
    return false;
  }
  return providerPanel.value?.dirty || JSON.stringify(draft.value) !== savedSnapshot.value;
});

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

const templateCount = computed(
  () =>
    (draft.value.prompt_templates?.preset_templates?.length || 0) +
    (draft.value.prompt_templates?.personas?.length || 0),
);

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
    badge: draftAvailableModels.value.length || null,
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
    value: "generation",
    label: t("config.nav.generation", "生成与工具"),
    icon: "$tools",
    badge: null,
  },
  {
    value: "templates",
    label: t("config.nav.templates", "预设与人设"),
    icon: "$images",
    badge: templateCount.value || null,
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

function applyPayload(data) {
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
    applyPayload(data);
  } catch (error) {
    errorMessage.value = error?.message || t("error.generic", "操作失败");
  } finally {
    loading.value = false;
  }
}

function selectSection(section) {
  if (section === activeSection.value) return;
  if (providerPanel.value?.dirty && !providerPanel.value.saveEditor()) return;
  activeSection.value = section;
}

function discardChanges() {
  if (!savedSnapshot.value) {
    return;
  }
  providerPanel.value?.closeEditor();
  draft.value = JSON.parse(savedSnapshot.value);
  notify(t("config.discarded", "已还原未保存的修改"), "info");
}

async function saveConfig() {
  if (providerPanel.value?.dirty && !providerPanel.value.saveEditor()) return;
  saving.value = true;
  try {
    const snapshot = JSON.parse(savedSnapshot.value);
    const keys = Object.keys(draft.value).filter(key => JSON.stringify(snapshot[key]) !== JSON.stringify(draft.value[key]));
    const pick = obj => Object.fromEntries(keys.map(key => [key, obj[key]]));
    const data = await apiPost("page/config/save", { config: pick(draft.value), base: pick(snapshot) });
    applyPayload(data);
    notify(t("config.saved", "配置已保存并热生效"));
    emit("config-saved");
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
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
    if (!isDirty.value) {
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

.save-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 14px 20px;
  position: sticky;
  top: 12px;
  z-index: 4;
}

.save-bar__actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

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
