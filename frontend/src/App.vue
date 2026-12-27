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
                :class="{ 'plugin-tab--active': (tab === 'persona' ? 'preset' : tab) === item.value }"
                :aria-selected="(tab === 'persona' ? 'preset' : tab) === item.value"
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
        <TasksView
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
        <ConfigView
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
import { computed, onMounted, provide, reactive, ref, watch } from "vue";
import {nextTick} from "vue";
import { waitForBridge } from "./bridge";
import { apiGet } from "./api";
import { isDark, syncContext, t } from "./i18n";
import { THEME_DARK, THEME_LIGHT } from "./theme";
import OverviewView from "./views/OverviewView.vue";
import GenerateView from "./views/GenerateView.vue";
import TasksView from "./views/TasksView.vue";
import GalleryView from "./views/GalleryView.vue";
import ConfigView from "./views/ConfigView.vue";

const tab = ref("overview");
const initialTemplate = ref(null);
watch(tab, value => { if (value !== "generate") initialTemplate.value = null; });
const settingsOpened = ref(false);
watch(tab, value => {
  if (["config", "preset", "persona"].includes(value)) settingsOpened.value = true;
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

<style>
:root {
  --astrbot-radius-control: 12px;
  --astrbot-radius-menu: 16px;
  --astrbot-radius-card: 16px;
  --astrbot-radius-pill: 999px;
  --astrbot-menu-shadow: 0 12px 28px rgba(15, 23, 42, 0.1);
}

html,
body {
  margin: 0;
  padding: 0;
  background: rgb(var(--v-theme-background));
  color: rgb(var(--v-theme-on-surface));
  font-family:
    "SF Pro Display", "SF Pro Text", -apple-system, BlinkMacSystemFont,
    "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC",
    "Microsoft YaHei", sans-serif;
  -webkit-font-smoothing: antialiased;
}

.v-application {
  background: rgb(var(--v-theme-background));
}

/* Three-tier light elevation (#f2f2f7 chrome -> #f8f9fb canvas -> #ffffff cards) */
.stats-page, .v-overlay {
  --stats-bg: rgb(var(--v-theme-background));
  --stats-surface: rgb(var(--v-theme-surface));
  --stats-card: #ffffff;
  --stats-card-border: rgba(15, 23, 42, 0.07);
  --stats-card-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
  --stats-text: rgb(var(--v-theme-on-surface));
  --stats-muted: rgba(var(--v-theme-on-surface), 0.72);
  --stats-subtle: rgba(var(--v-theme-on-surface), 0.62);
  --stats-border: rgba(var(--v-theme-on-surface), 0.1);
  --stats-border-strong: rgba(var(--v-theme-on-surface), 0.18);
  --stats-soft: rgba(var(--v-theme-primary), 0.1);
  --stats-soft-strong: rgba(var(--v-theme-primary), 0.16);
  --stats-success-soft: rgba(var(--v-theme-success), 0.12);
  --stats-warning-soft: rgba(var(--v-theme-warning), 0.16);
  --stats-error-soft: rgba(var(--v-theme-error), 0.12);
}
.stats-page {
  min-height: 100vh;
  background: var(--stats-bg);
  font-size: 14.5px;
  line-height: 1.55;
}

.stats-page.is-dark, .v-overlay.v-theme--PurpleThemeDark {
  --stats-card: rgba(var(--v-theme-on-surface), 0.06);
  --stats-card-border: rgba(255, 255, 255, 0.08);
  --stats-card-shadow: none;
  --stats-muted: rgba(var(--v-theme-on-surface), 0.78);
  --stats-subtle: rgba(var(--v-theme-on-surface), 0.66);
  --stats-border: rgba(var(--v-theme-on-surface), 0.15);
  --stats-border-strong: rgba(var(--v-theme-on-surface), 0.22);
  --stats-soft: rgba(var(--v-theme-primary), 0.14);
  --stats-soft-strong: rgba(var(--v-theme-primary), 0.22);
  --stats-success-soft: rgba(var(--v-theme-success), 0.18);
  --stats-warning-soft: rgba(var(--v-theme-warning), 0.22);
  --stats-error-soft: rgba(var(--v-theme-error), 0.18);
}

.stats-shell {
  max-width: 1580px;
  margin: 0 auto;
  padding: 20px 24px 40px;
  color: var(--stats-text);
  font-family:
    "SF Pro Display", "SF Pro Text", -apple-system, BlinkMacSystemFont,
    "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC",
    "Microsoft YaHei", sans-serif;
}

.loading-wrap {
  display: flex;
  justify-content: center;
  padding: 64px 0;
}

/* Topbar & AstrBot 4.30 PluginWorkspace-style tabs */
.page-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  margin-bottom: 24px;
}

.page-topbar__left {
  display: flex;
  align-items: center;
  min-width: 0;
}

.page-topbar__right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.plugin-tabs {
  align-items: center;
  display: inline-flex;
  gap: 4px;
  flex-wrap: wrap;
}

.plugin-tab {
  align-items: center;
  background: transparent;
  border: 1px solid transparent;
  border-radius: var(--astrbot-radius-control);
  color: rgba(var(--v-theme-on-surface), 0.66);
  cursor: pointer;
  display: inline-flex;
  font-family: inherit;
  font-size: 14.5px;
  font-weight: 500;
  gap: 7px;
  height: 40px;
  padding: 0 12px;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease;
}

.plugin-tab:hover {
  background: rgba(var(--v-theme-on-surface), 0.05);
  color: rgba(var(--v-theme-on-surface), 0.86);
}

.plugin-tab--active {
  background: var(--stats-card);
  border-color: var(--stats-card-border);
  box-shadow: var(--stats-card-shadow);
  color: rgba(var(--v-theme-on-surface), 0.95);
  font-weight: 600;
}

.plugin-tab--active:hover {
  background: var(--stats-card);
  color: rgba(var(--v-theme-on-surface), 0.98);
}

.current-model-link{text-transform:none;max-width:min(50vw,340px)}
.current-model-link .v-btn__content{min-width:0}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 34px;
  padding: 4px 13px;
  border-radius: var(--astrbot-radius-pill);
  border: 1px solid var(--stats-card-border);
  background: var(--stats-card);
  box-shadow: var(--stats-card-shadow);
  color: var(--stats-muted);
  font-size: 13.5px;
  font-weight: 500;
  white-space: nowrap;
}

.status-pill--primary {
  background: var(--stats-soft);
  border-color: transparent;
  box-shadow: none;
  color: rgb(var(--v-theme-primary));
}

.status-pill--warning {
  background: var(--stats-warning-soft);
  border-color: transparent;
  box-shadow: none;
  color: rgb(var(--v-theme-warning));
}

.action-btn {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 40px;
  padding: 0 16px;
  border: 0;
  border-radius: var(--astrbot-radius-control);
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
  font-family: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    opacity 0.16s ease;
}

.action-btn:hover:not(:disabled) {
  background: var(--stats-soft-strong);
}

.action-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

/* Shared StatsPage card & grid primitives */
.stat-card {
  border: 1px solid var(--stats-card-border);
  border-radius: var(--astrbot-radius-card);
  background: var(--stats-card);
  box-shadow: var(--stats-card-shadow);
}

.overview-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 20px;
}

.panel-grid {
  display: grid;
  grid-template-columns: 1.6fr 0.9fr;
  gap: 20px;
  margin-bottom: 20px;
  align-items: stretch;
}

.panel-grid--equal {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.panel-grid > * {
  min-width: 0;
  width: 100%;
}

.overview-card {
  isolation: isolate;
  overflow: hidden;
  padding: 20px 20px 18px;
  position: relative;
}

.card-icon {
  align-items: center;
  bottom: -20px;
  color: rgb(var(--v-theme-primary));
  display: inline-flex;
  height: 96px;
  justify-content: center;
  opacity: 0.09;
  pointer-events: none;
  position: absolute;
  right: -18px;
  width: 96px;
  z-index: -1;
}

.stats-page.is-dark .card-icon {
  opacity: 0.14;
}

.overview-card .card-label,
.overview-card .card-value,
.overview-card .card-note {
  position: relative;
  z-index: 1;
}

.card-label {
  color: var(--stats-muted);
  font-size: 14px;
  font-weight: 500;
}

.card-value {
  margin-top: 8px;
  font-size: clamp(26px, 2.2vw, 36px);
  line-height: 1.1;
  font-weight: 700;
  letter-spacing: -0.03em;
  font-variant-numeric: tabular-nums;
}

.card-note {
  margin-top: 8px;
  color: var(--stats-muted);
  font-size: 13px;
  line-height: 1.5;
}

.panel-card {
  padding: 24px 26px;
}

.card-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 18px;
  margin-bottom: 22px;
  flex-wrap: wrap;
}

.card-head.compact {
  margin-bottom: 18px;
  align-items: center;
}

.section-toolbar {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: center;
  flex-wrap: wrap;
  margin-bottom: 20px;
}

.eyebrow-label {
  font-size: 11.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.07em;
  color: rgb(var(--v-theme-primary));
  margin-bottom: 4px;
}

.section-title {
  font-size: 21px;
  font-weight: 650;
  letter-spacing: -0.02em;
  line-height: 1.32;
  margin: 0;
  overflow-wrap: anywhere;
}

.section-subtitle {
  margin: 6px 0 0;
  color: var(--stats-muted);
  font-size: 14px;
  line-height: 1.58;
}

.section-metric {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
}

.metric-label {
  color: var(--stats-muted);
  font-size: 13px;
}

.metric-value {
  font-size: 24px;
  font-weight: 650;
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
}

/* Pill segmented switch from StatsPage */
.range-switch {
  display: inline-flex;
  gap: 4px;
  padding: 4px;
  border: 1px solid var(--stats-border);
  border-radius: var(--astrbot-radius-pill);
  background: var(--stats-surface);
  flex-wrap: wrap;
}

.stats-page.is-dark .range-switch {
  border-color: var(--stats-border-strong);
}

.range-chip {
  border: 0;
  border-radius: var(--astrbot-radius-pill);
  background: transparent;
  color: var(--stats-muted);
  padding: 8px 16px;
  font-family: inherit;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  transition:
    background-color 0.18s ease,
    color 0.18s ease;
}

.range-chip:hover:not(.active) {
  color: var(--stats-text);
}

.range-chip.active {
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.stats-page.is-dark .range-chip.active {
  background: var(--stats-soft-strong);
}

.empty-state {
  color: var(--stats-muted);
  font-size: 14.5px;
  padding: 24px 0;
}

.empty-state.centered {
  text-align: center;
  padding: 48px 16px;
}

/* Soft Vuetify field borders & AstrBot 4.30 menu styling */
.stats-page .v-field--variant-outlined,
.v-overlay .v-field--variant-outlined {
  border-radius: var(--astrbot-radius-control) !important;
  font-size: 14.5px;
}

.stats-page .v-field--variant-outlined .v-field__input,
.v-overlay .v-field--variant-outlined .v-field__input {
  font-size: 14.5px;
  line-height: 1.5;
}

.stats-page .v-field--variant-outlined .v-field__outline__start,
.v-overlay .v-field--variant-outlined .v-field__outline__start {
  border-radius: var(--astrbot-radius-control) 0 0 var(--astrbot-radius-control) !important;
}

.stats-page .v-field--variant-outlined .v-field__outline__end,
.v-overlay .v-field--variant-outlined .v-field__outline__end {
  border-radius: 0 var(--astrbot-radius-control) var(--astrbot-radius-control) 0 !important;
}

.stats-page .v-field--variant-outlined .v-field__outline__start,
.stats-page .v-field--variant-outlined .v-field__outline__end,
.stats-page .v-field--variant-outlined .v-field__outline__notch::before,
.stats-page .v-field--variant-outlined .v-field__outline__notch::after,
.v-overlay .v-field--variant-outlined .v-field__outline__start,
.v-overlay .v-field--variant-outlined .v-field__outline__end,
.v-overlay .v-field--variant-outlined .v-field__outline__notch::before,
.v-overlay .v-field--variant-outlined .v-field__outline__notch::after {
  border-color: rgba(var(--v-theme-on-surface),0.28);
  opacity: 1;
}

.stats-page .v-field--focused .v-field__outline__start,
.stats-page .v-field--focused .v-field__outline__end,
.stats-page .v-field--focused .v-field__outline__notch::before,
.stats-page .v-field--focused .v-field__outline__notch::after,
.v-overlay .v-field--focused .v-field__outline__start,
.v-overlay .v-field--focused .v-field__outline__end,
.v-overlay .v-field--focused .v-field__outline__notch::before,
.v-overlay .v-field--focused .v-field__outline__notch::after {
  border-color: rgb(var(--v-theme-primary)) !important;
}

/* Clean, unified dialog chrome matching dashboard cards */
.ig-dialog-card {
  border-radius: 18px !important;
  overflow: hidden;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.ig-dialog-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 20px 24px 16px;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.ig-dialog-title {
  margin: 0;
  font-size: 19px;
  font-weight: 650;
  line-height: 1.35;
  letter-spacing: -0.01em;
  color: rgb(var(--v-theme-on-surface));
}

.ig-dialog-subtitle {
  margin: 4px 0 0;
  font-size: 13.5px;
  line-height: 1.5;
  color: rgba(var(--v-theme-on-surface), 0.7);
}

.ig-dialog-body {
  padding: 20px 24px !important;
}

.ig-dialog-actions {
  padding: 14px 24px 18px !important;
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.08);
  gap: 8px;
}

/* Readable toggle switch setting cards */
.setting-switch-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 16px 18px;
  border-radius: 14px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  transition: border-color 0.16s ease;
}

.setting-switch-card:hover {
  border-color: var(--stats-border-strong);
}

.setting-switch-card__text {
  min-width: 0;
  flex: 1 1 auto;
}

.setting-switch-card__title {
  font-size: 14.5px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--stats-text);
}

.setting-switch-card__desc {
  margin-top: 4px;
  font-size: 13px;
  line-height: 1.55;
  color: var(--stats-muted);
}

/* Shared config panel layout & utility classes */
.cfg-grid {display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px; align-items:start}
@media(max-width:760px){.cfg-grid{grid-template-columns:minmax(0,1fr)}}
.cfg-grid > * {min-width:0}
.cfg-stack {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.select-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 14px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  margin-bottom: 12px;
}

.select-bar__left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.select-bar__text {
  font-size: 13.5px;
  color: var(--stats-muted);
}

.batch-bar__group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.batch-bar__divider {
  width: 1px;
  height: 26px;
  background: var(--stats-border-strong);
}

.hint-banner {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 16px 18px;
  border-radius: 14px;
  background: rgba(var(--v-theme-on-surface), 0.035);
  border: 1px dashed var(--stats-border-strong);
  color: var(--stats-muted);
  font-size: 13.5px;
  line-height: 1.55;
}

.count-tag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 26px;
  height: 24px;
  padding: 0 9px;
  margin-left: 8px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 650;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
  vertical-align: middle;
}

.v-overlay.v-menu > .v-overlay__content {
  border-radius: var(--astrbot-radius-menu) !important;
  box-shadow: var(--astrbot-menu-shadow) !important;
}

.v-overlay.v-menu > .v-overlay__content > .v-list,
.v-overlay.v-menu > .v-overlay__content > .v-card {
  padding: 6px !important;
  border-radius: var(--astrbot-radius-menu) !important;
  border: 1px solid rgba(15, 23, 42, 0.08) !important;
  background: rgb(var(--v-theme-surface)) !important;
  box-shadow: none !important;
}

.v-overlay.v-menu .v-list-item {
  min-height: 40px !important;
  padding: 7px 14px !important;
  margin: 2px 0;
  border-radius: 10px !important;
  transition:
    background-color 0.14s ease,
    color 0.14s ease;
}

.v-overlay.v-menu .v-list-item:hover {
  background: rgba(var(--v-theme-on-surface), 0.05);
}

.v-overlay.v-menu .v-list-item-title {
  font-size: 14px !important;
  font-weight: 500;
  line-height: 1.45;
}

.v-overlay.v-menu .v-list-item--active {
  background: rgba(var(--v-theme-primary), 0.1) !important;
  color: rgb(var(--v-theme-primary)) !important;
}

.v-overlay.v-menu .v-list-item--active .v-list-item-title {
  font-weight: 600;
}

.v-overlay.v-menu .v-list-item--active > .v-list-item__overlay,
.v-overlay.v-menu .v-list-item:hover > .v-list-item__overlay {
  opacity: 0 !important;
}

.v-theme--PurpleThemeDark.v-overlay.v-menu > .v-overlay__content,
.v-theme--PurpleThemeDark .v-overlay.v-menu > .v-overlay__content {
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.42) !important;
}

.v-theme--PurpleThemeDark.v-overlay.v-menu > .v-overlay__content > .v-list,
.v-theme--PurpleThemeDark.v-overlay.v-menu > .v-overlay__content > .v-card {
  border-color: rgba(255, 255, 255, 0.12) !important;
}

.v-theme--PurpleThemeDark.v-overlay.v-menu .v-list-item--active {
  background: rgba(var(--v-theme-primary), 0.18) !important;
}

/* Subtle custom scrollbar for internal panels */
.stats-scroll {
  scrollbar-width: thin;
  scrollbar-color: rgba(var(--v-theme-on-surface), 0.18) transparent;
}

.stats-scroll::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}

.stats-scroll::-webkit-scrollbar-track {
  background: transparent;
}

.stats-scroll::-webkit-scrollbar-thumb {
  border-radius: 999px;
  background: rgba(var(--v-theme-on-surface), 0.16);
}

.stats-scroll::-webkit-scrollbar-thumb:hover {
  background: rgba(var(--v-theme-on-surface), 0.28);
}

.prompt-clamp {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.thumb {
  position: relative;
  display: grid;
  place-items: center;
  width: 100%;
  aspect-ratio: 1;
  overflow: hidden;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.05);
  cursor: pointer;
}

.thumb img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.thumb--empty {
  cursor: default;
}

.lightbox-image {
  max-width: 100%;
  max-height: 72vh;
  object-fit: contain;
  border-radius: 10px;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12.5px;
}

@media (max-width: 1080px) {
  .overview-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .panel-grid,
  .panel-grid--equal {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .stats-shell {
    padding: 12px 10px 24px;
  }

  .overview-grid {
    grid-template-columns: 1fr;
  }

  .panel-card {
    padding: 18px;
    border-radius: 14px;
  }

  .section-metric {
    align-items: flex-start;
  }
}
</style>

<style>.provider-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr));
  gap: 16px;
}

.provider-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px 22px;
  border-radius: 16px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.provider-card:hover {
  border-color: var(--stats-border-strong);
  box-shadow: 0 4px 16px rgba(15, 23, 42, 0.05);
}

.provider-card__head {
  flex-wrap: wrap;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.provider-card__title-wrap {
  min-width: 0;
  flex: 1 1 160px;
}

.provider-card__name {
  font-size: 16.5px;
  font-weight: 650;
  line-height: 1.35;
  word-break: break-word;
}

.provider-card__type {
  display: inline-flex;
  align-items: center;
  margin-top: 5px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.provider-card__type--muted {
  background: rgba(var(--v-theme-on-surface), 0.06);
  color: var(--stats-muted);
}

.provider-card__actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.provider-card__meta {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  font-size: 13.5px;
  color: var(--stats-muted);
}

.provider-card__meta span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.provider-card__models {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.model-chip {
  max-width: 100%;
  overflow-wrap: anywhere;
  padding: 4px 10px;
  border-radius: 8px;
  font-size: 12.5px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  background: var(--stats-card);
  border: 1px solid var(--stats-border);
}

.model-chip--more {
  color: var(--stats-muted);
}

.config-main .v-tabs {
  display: inline-flex;
  width: fit-content;
  max-width: 100%;
  align-self: flex-start;
  background: rgba(var(--v-theme-on-surface), 0.05);
  border-radius: 12px;
  padding: 4px;
  height: auto;
}
.config-main .v-tabs .v-tab {
  border-radius: 9px !important;
  height: 38px !important;
}
.config-main .v-tabs .v-tab--selected {
  background: rgb(var(--v-theme-primary));
  color: rgb(var(--v-theme-on-primary)) !important;
  font-weight: 700;
}
.config-main .v-tab__slider {
  display: none;
}
.config-main :focus-visible {
  scroll-margin-top: 100px;
}
</style>