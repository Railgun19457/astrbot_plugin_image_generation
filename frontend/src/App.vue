<template>
  <v-app :theme="themeName">
    <v-main class="stats-page" :class="{ 'is-dark': isDark }">
      <div class="stats-shell">
        <header class="page-topbar">
          <div class="page-topbar__left">
            <nav class="plugin-tabs" role="tablist">
              <button
                v-for="item in navTabs"
                :key="item.value"
                type="button"
                role="tab"
                class="plugin-tab"
                :class="{ 'plugin-tab--active': (['persona', 'nai-artists'].includes(tab) ? 'preset' : tab) === item.value }"
                :aria-selected="(['persona', 'nai-artists'].includes(tab) ? 'preset' : tab) === item.value"
                @click="tab = item.value"
              >
                <v-icon :icon="item.icon" size="18" />
                <span>{{ item.label }}</span>
              </button>
            </nav>
          </div>

          <div class="page-topbar__right">
            <span
              v-if="pluginState && pluginState.initialized === false"
              class="status-pill status-pill--warning"
            >
              {{ t("status.notReady", "未初始化") }}
            </span>

            <v-btn v-if="pluginState?.current_model" class="current-model-link" variant="tonal"
              color="primary" prepend-icon="$image" title="设置默认模型" @click="goToRouting">
              <span class="text-truncate">{{ pluginState.routes?.[pluginState.current_model]?.display_name || pluginState.model_names?.[pluginState.current_model] || pluginState.current_model }}</span>
            </v-btn>

            <button
              type="button"
              class="action-btn"
              :disabled="loadingState"
              @click="reloadAll"
            >
              <v-icon
                icon="$refresh"
                size="18"
                :class="{ 'spin-icon': loadingState }"
              />
              <span>{{ t("refresh", "刷新") }}</span>
            </button>
          </div>
        </header>

        <v-alert
          v-if="loadError"
          type="error"
          variant="tonal"
          density="comfortable"
          rounded="lg"
          class="mb-4"
          :text="loadError"
        />

        <OverviewView v-if="tab === 'overview'" :refresh-key="refreshKey" />
        <GenerateView
          :initial-template="initialTemplate"
          v-else-if="tab === 'generate'"
          :plugin-state="pluginState"
          :refresh-key="refreshKey"
          @open-task="openTask"
        />
        <TasksView @generate="initialTemplate={task:$event};tab='generate'"
          v-else-if="tab === 'tasks'"
          :refresh-key="refreshKey"
          :pending-task-id="pendingTaskId"
          @consume-pending-task="pendingTaskId = ''"
        />
        <GalleryView
          v-else-if="tab === 'gallery'"
          :refresh-key="refreshKey"
          @open-task="openTask"
        />
        <NAIArtistCatalogView
          v-if="artistCatalogOpened"
          v-show="tab === 'nai-artists'"
          :refresh-key="refreshKey"
          @configure="tab = $event || 'preset'"
        />
        <ConfigView
          :plugin-state="pluginState"
          ref="settings" v-if="settingsOpened"
          v-show="['config','preset','persona'].includes(tab)"
          :workspace="tab"
          :refresh-key="refreshKey"
          @generate="initialTemplate = $event; tab = 'generate'"
          @configure="tab = $event || 'config'"
          @config-saved="handleConfigSaved"
        />
      </div>
    </v-main>

    <v-snackbar v-model="snackbar.show" :color="snackbar.color" timeout="2600">
      {{ snackbar.text }}
    </v-snackbar>
  </v-app>
</template>

<script setup>
import { computed, nextTick, onMounted, provide, reactive, ref, watch } from "vue";
import { waitForBridge } from "./bridge";
import { apiGet } from "./api";
import { isDark, syncContext, t } from "./i18n";
import { THEME_DARK, THEME_LIGHT } from "./theme";
import OverviewView from "./views/OverviewView.vue";
import GenerateView from "./views/GenerateView.vue";
import TasksView from "./views/TasksView.vue";
import GalleryView from "./views/GalleryView.vue";
import ConfigView from "./views/ConfigView.vue";
import NAIArtistCatalogView from "./views/NAIArtistCatalogView.vue";

const tab = ref("overview");
const initialTemplate = ref(null);
watch(tab, value => { if (value !== "generate") initialTemplate.value = null; });
const settingsOpened = ref(false);
const artistCatalogOpened = ref(false);
watch(tab, value => {
  if (["config", "preset", "persona"].includes(value)) settingsOpened.value = true;
  if (value === "nai-artists") artistCatalogOpened.value = true;
});
const pluginState = ref(null);
const loadingState = ref(false);
const loadError = ref("");
const refreshKey = ref(0);
const settings=ref(null);
const pendingTaskId = ref("");

const snackbar = reactive({ show: false, text: "", color: "success" });

const themeName = computed(() => (isDark.value ? THEME_DARK : THEME_LIGHT));


const navTabs = computed(() => [
  { value: "overview", label: t("nav.overview", "概览"), icon: "$dashboard" },
  { value: "generate", label: t("nav.generate", "生成"), icon: "$plus" },
  { value: "tasks", label: t("nav.tasks", "任务"), icon: "$list" },
  { value: "gallery", label: t("nav.gallery", "图库"), icon: "$images" },

  { value: "preset", label: "提示词", icon: "$layers" },
  { value: "config", label: t("nav.config", "配置"), icon: "$cog" },
]);

function notify(text, color = "success") {
  snackbar.text = text;
  snackbar.color = color;
  snackbar.show = true;
}

provide("notify", notify);

async function goToRouting(){
  settingsOpened.value=true;
  tab.value="config";
  await nextTick();
  settings.value?.selectSection("routing");
}

async function loadState() {
  loadingState.value = true;
  loadError.value = "";
  try {
    pluginState.value = await apiGet("page/state");
  } catch (error) {
    loadError.value = error?.message || t("error.generic", "操作失败");
  } finally {
    loadingState.value = false;
  }
}

async function reloadAll() {
  await loadState();
  refreshKey.value += 1;
}

async function handleConfigSaved() {
  await loadState();
}

function openTask(taskId) {
  const targetId = taskId ? String(taskId) : "";
  const alreadyOnTasks = tab.value === "tasks";
  pendingTaskId.value = targetId;
  tab.value = "tasks";
  if (alreadyOnTasks) {
    refreshKey.value += 1;
  }
}

onMounted(async () => {
  const bridge = await waitForBridge();
  syncContext(bridge.getContext?.());
  if (typeof bridge.onContext === "function") {
    bridge.onContext(syncContext);
  }
  await loadState();
});
</script>

