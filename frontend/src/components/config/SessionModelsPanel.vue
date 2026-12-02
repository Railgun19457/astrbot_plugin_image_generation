<template>
  <div class="cfg-stack">
    <!-- Top Summary & Global Default Model -->
    <section class="stat-card panel-card">
      <div class="card-head">
        <div>
          <div class="eyebrow-label">Session Management</div>
          <h2 class="section-title">
            {{ t("config.sessions.title", "会话管理") }}
          </h2>
          <p class="section-subtitle">
            {{
              t(
                "config.sessions.subtitle",
                "统一管理各群聊与私聊的模型绑定、黑白名单、审核白名单与今日用量，支持批量操作并即时生效。",
              )
            }}
          </p>
        </div>

        <div class="cfg-actions">
          <v-btn
            v-if="invalidCount > 0"
            color="warning"
            variant="tonal"
            rounded="lg"
            prepend-icon="$alert"
            :loading="busy"
            @click="clearInvalid"
          >
            {{
              t("config.sessions.clearInvalid", "清理 {count} 条失效绑定", {
                count: invalidCount,
              })
            }}
          </v-btn>
          <v-btn
            v-if="overrideCount > 0"
            color="error"
            variant="text"
            rounded="lg"
            prepend-icon="$reset"
            :loading="busy"
            @click="confirmResetAll = true"
          >
            {{ t("config.sessions.resetAll", "全部恢复默认模型") }}
          </v-btn>
          <v-btn
            color="primary"
            variant="flat"
            rounded="lg"
            prepend-icon="$plus"
            @click="openAddDialog"
          >
            {{ t("config.sessions.addSession", "添加会话") }}
          </v-btn>
        </div>
      </div>

      <!-- Summary KPI Strip -->
      <div class="summary-strip">
        <div class="summary-tile">
          <div class="summary-tile__label">已知会话</div>
          <div class="summary-tile__value">{{ knownSessions.length }}</div>
        </div>
        <div class="summary-tile">
          <div class="summary-tile__label">独立模型绑定</div>
          <div class="summary-tile__value summary-tile__value--primary">
            {{ overrideCount }}
          </div>
        </div>
        <div class="summary-tile">
          <div class="summary-tile__label">黑名单 / 白名单</div>
          <div class="summary-tile__value">
            <span class="text-error">{{ blacklistCount }}</span>
            <span class="summary-tile__sep">/</span>
            <span class="text-success">{{ whitelistCount }}</span>
          </div>
        </div>
        <div class="summary-tile">
          <div class="summary-tile__label">今日生图总量</div>
          <div class="summary-tile__value">{{ totalTodayUsed }}</div>
        </div>
      </div>

      <!-- Global Default Model Switch -->
      <div class="global-default-bar">
        <div class="global-default-bar__info">
          <div class="global-default-bar__label">
            {{ t("config.sessions.globalDefault", "全局默认模型") }}
          </div>
          <div class="global-default-bar__hint">
            {{
              t(
                "config.sessions.globalDefaultHint",
                "未单独指定模型的会话都会使用此模型；在此切换后即时生效。",
              )
            }}
          </div>
        </div>
        <v-select
          :model-value="currentModel"
          :items="availableModels"
          :disabled="!availableModels.length || switchingGlobal"
          :loading="switchingGlobal"
          :placeholder="t('config.sessions.noModels', '请先在供应商页配置模型')"
          density="comfortable"
          variant="outlined"
          hide-details
          prepend-inner-icon="$image"
          class="global-default-bar__select"
          @update:model-value="switchGlobalModel"
        />
      </div>

      <!-- Search + Multi-Filter Toolbar -->
      <div class="session-toolbar">
        <v-text-field
          v-model="keyword"
          :placeholder="
            t(
              'config.sessions.searchPlaceholder',
              '搜索群名 / 昵称 / 平台 / UMO / 模型',
            )
          "
          prepend-inner-icon="$search"
          variant="outlined"
          density="comfortable"
          hide-details
          clearable
          class="session-toolbar__search"
        />
        <div class="range-switch">
          <button
            v-for="item in filterTabs"
            :key="item.value"
            type="button"
            class="range-chip"
            :class="{ active: filterMode === item.value }"
            @click="filterMode = item.value"
          >
            {{ item.label }}
          </button>
        </div>
      </div>

      <!-- Selection & Batch Operations Bar -->
      <div class="select-bar">
        <div class="select-bar__left">
          <v-checkbox
            :model-value="allFilteredSelected"
            :indeterminate="someFilteredSelected && !allFilteredSelected"
            :disabled="!filteredSessions.length"
            density="compact"
            hide-details
            @update:model-value="toggleSelectAllFiltered"
          />
          <span class="select-bar__text">
            <template v-if="selectedUmos.length">
              已选择 <strong>{{ selectedUmos.length }}</strong> 个会话
            </template>
            <template v-else>
              勾选左侧复选框可进行批量切换模型、拉黑/加白、免审及清零今日用量
            </template>
          </span>
          <v-btn
            v-if="selectedUmos.length"
            size="small"
            variant="text"
            @click="selectedUmos = []"
          >
            取消选择
          </v-btn>
        </div>
      </div>

      <div v-if="selectedUmos.length" class="batch-bar">
        <div class="batch-bar__group">
          <span class="batch-bar__label">模型：</span>
          <v-select
            v-model="batchModel"
            :items="batchModelOptions"
            item-title="title"
            item-value="value"
            placeholder="选择批量应用的模型"
            density="compact"
            variant="outlined"
            hide-details
            class="batch-bar__select"
          />
          <v-btn
            color="primary"
            variant="flat"
            size="small"
            rounded="lg"
            :loading="busy"
            @click="applyBatchModel"
          >
            应用模型
          </v-btn>
        </div>

        <div class="batch-bar__divider" />

        <div class="batch-bar__group">
          <span class="batch-bar__label">使用限制：</span>
          <v-btn
            color="error"
            variant="tonal"
            size="small"
            rounded="lg"
            :loading="busy"
            @click="applyBatchAccess('blacklist')"
          >
            加入黑名单
          </v-btn>
          <v-btn
            color="success"
            variant="tonal"
            size="small"
            rounded="lg"
            :loading="busy"
            @click="applyBatchAccess('whitelist')"
          >
            加入白名单
          </v-btn>
          <v-btn
            variant="tonal"
            size="small"
            rounded="lg"
            :loading="busy"
            @click="applyBatchAccess('normal')"
          >
            恢复正常
          </v-btn>
        </div>

        <div class="batch-bar__divider" />

        <div class="batch-bar__group">
          <span class="batch-bar__label">安全审核：</span>
          <v-btn
            color="secondary"
            variant="tonal"
            size="small"
            rounded="lg"
            :loading="busy"
            @click="applyBatchAccess('safety_whitelist_add')"
          >
            设为免审
          </v-btn>
          <v-btn
            variant="text"
            size="small"
            rounded="lg"
            :loading="busy"
            @click="applyBatchAccess('safety_whitelist_remove')"
          >
            取消免审
          </v-btn>
        </div>

        <div class="batch-bar__divider" />

        <div class="batch-bar__group">
          <v-btn
            color="warning"
            variant="tonal"
            size="small"
            rounded="lg"
            prepend-icon="$reset"
            :loading="busy"
            @click="applyBatchResetUsage"
          >
            清零今日用量
          </v-btn>
        </div>
      </div>

      <!-- Session Rows -->
      <div v-if="!filteredSessions.length" class="empty-state centered">
        {{
          knownSessions.length
            ? t("config.sessions.noMatch", "没有匹配的会话")
            : t(
                "config.sessions.empty",
                "暂无已知会话记录，可点击右上角“添加会话”手动填写 UMO。",
              )
        }}
      </div>

      <div v-else class="session-list">
        <div
          v-for="session in filteredSessions"
          :key="session.umo"
          class="session-row"
          :class="{
            'session-row--override': session.is_override,
            'session-row--blacklisted': session.is_blacklisted,
            'session-row--whitelisted': session.is_whitelisted,
            'session-row--selected': selectedUmoSet.has(session.umo),
          }"
        >
          <div class="session-row__check">
            <v-checkbox
              :model-value="selectedUmoSet.has(session.umo)"
              density="compact"
              hide-details
              @update:model-value="toggleSelectUmo(session.umo)"
            />
          </div>

          <div class="session-row__main">
            <div class="session-row__head">
              <span class="session-row__name" :title="session.display_name">
                {{ session.display_name }}
              </span>
              <span class="session-badge">{{ session.platform }}</span>
              <span class="session-badge session-badge--muted">
                {{ formatMessageType(session.message_type) }}
              </span>
              <span
                v-if="session.is_blacklisted"
                class="session-badge session-badge--error"
              >
                黑名单
              </span>
              <span
                v-else-if="session.is_whitelisted"
                class="session-badge session-badge--success"
              >
                白名单
              </span>
              <span
                v-if="session.is_safety_whitelisted"
                class="session-badge session-badge--info"
              >
                免审核
              </span>
              <span
                v-if="session.is_override && session.is_override_valid"
                class="session-badge session-badge--primary"
              >
                独立模型
              </span>
              <span
                v-else-if="session.is_override && !session.is_override_valid"
                class="session-badge session-badge--warning"
              >
                原模型已失效
              </span>
            </div>

            <div class="session-row__umo" :title="session.umo">
              {{ session.umo }}
            </div>

            <!-- Usage & Activity Line -->
            <div class="session-row__usage">
              <span
                class="usage-pill"
                :class="{
                  'usage-pill--over': isQuotaReached(session),
                  'usage-pill--active': session.today_used > 0 && !isQuotaReached(session),
                }"
              >
                今日用量:
                <strong>{{ session.today_used || 0 }}</strong>
                <template v-if="session.daily_limit_enabled && !session.is_whitelisted">
                  / {{ session.daily_limit }} 张
                </template>
                <template v-else-if="session.is_whitelisted">
                  / ∞ 张（白名单）
                </template>
                <template v-else>
                  张
                </template>
              </span>
              <span v-if="session.today_reserved > 0" class="usage-meta">
                进行中 {{ session.today_reserved }} 张
              </span>
              <span v-if="session.total_tasks > 0" class="usage-meta">
                历史 {{ session.total_tasks }} 任务 · {{ session.total_images }} 图
              </span>
              <button
                v-if="session.today_used > 0"
                type="button"
                class="usage-reset-link"
                :disabled="busyUmo === session.umo"
                @click="resetSingleUsage(session.umo)"
              >
                清零今日用量
              </button>
            </div>
          </div>

          <div class="session-row__controls">
            <div class="session-row__model-box">
              <v-select
                :model-value="session.session_model || ''"
                :items="sessionSelectItems(session)"
                item-title="title"
                item-value="value"
                :disabled="busyUmo === session.umo"
                :loading="busyUmo === session.umo"
                density="compact"
                variant="outlined"
                hide-details
                class="session-row__select"
                @update:model-value="(val) => setSessionModel(session.umo, val)"
              />
              <v-btn
                v-if="session.is_override"
                icon="$reset"
                size="small"
                variant="text"
                color="secondary"
                :disabled="busyUmo === session.umo"
                :title="t('config.sessions.resetOne', '恢复跟随全局默认')"
                @click="setSessionModel(session.umo, '')"
              />
            </div>

            <!-- Quick Per-Session Access & Safety Toggle -->
            <div class="session-row__access">
              <div class="access-wrap">
                <span class="access-label">使用限制</span>
                <div class="access-segment" role="group" aria-label="使用限制黑白名单">
                  <button
                    type="button"
                    class="access-btn"
                    :class="{
                      'access-btn--normal':
                        !session.is_blacklisted && !session.is_whitelisted,
                    }"
                    :disabled="busyUmo === session.umo"
                    title="正常：遵循「使用限制」中的频率限制与每日额度"
                    @click="setSingleAccess(session.umo, 'normal')"
                  >
                    正常
                  </button>
                  <button
                    type="button"
                    class="access-btn"
                    :class="{ 'access-btn--whitelist': session.is_whitelisted }"
                    :disabled="busyUmo === session.umo"
                    title="使用限制白名单：跳过黑名单、频率限制与每日额度（仍记录用量）"
                    @click="setSingleAccess(session.umo, 'whitelist')"
                  >
                    白名单
                  </button>
                  <button
                    type="button"
                    class="access-btn"
                    :class="{ 'access-btn--blacklist': session.is_blacklisted }"
                    :disabled="busyUmo === session.umo"
                    title="使用限制黑名单：禁止该会话使用生图功能"
                    @click="setSingleAccess(session.umo, 'blacklist')"
                  >
                    黑名单
                  </button>
                </div>
              </div>

              <button
                type="button"
                class="safety-toggle-btn"
                :class="{ 'safety-toggle-btn--on': session.is_safety_whitelisted }"
                :disabled="busyUmo === session.umo"
                :title="
                  session.is_safety_whitelisted
                    ? '安全审核白名单：当前跳过提示词与图片审核，点击取消'
                    : '点击加入「安全审核」白名单（跳过提示词与图片审核）'
                "
                @click="
                  setSingleAccess(
                    session.umo,
                    session.is_safety_whitelisted
                      ? 'safety_whitelist_remove'
                      : 'safety_whitelist_add',
                  )
                "
              >
                <v-icon icon="$shield" size="15" />
                <span>免审</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- Add Session Dialog -->
    <v-dialog v-model="addDialog.open" max-width="560">
      <v-card class="ig-dialog-card">
        <div class="ig-dialog-head">
          <div>
            <h3 class="ig-dialog-title">
              {{ t("config.sessions.addDialogTitle", "添加会话规则") }}
            </h3>
            <p class="ig-dialog-subtitle">
              手动录入尚未出现过的会话 UMO，可同时设置独立模型或黑白名单。
            </p>
          </div>
          <v-btn
            icon="$close"
            variant="text"
            size="small"
            @click="addDialog.open = false"
          />
        </div>
        <v-card-text class="ig-dialog-body">
          <div class="cfg-dialog-stack">
            <ConfigField
              :label="t('config.sessions.umoLabel', '会话 UMO')"
              :description="
                t(
                  'config.sessions.umoHint',
                  '可在 AstrBot 日志、任务页详情或 /sid 指令中获取会话 UMO。',
                )
              "
              required
            >
              <v-text-field
                v-model="addDialog.umo"
                placeholder="例如: aiocqhttp:GroupMessage:123456789"
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>

            <ConfigField
              :label="t('config.sessions.modelLabel', '绑定模型（可选）')"
              description="留空或选“跟随全局默认”则不单独绑定模型。"
            >
              <v-select
                v-model="addDialog.model"
                :items="batchModelOptions"
                item-title="title"
                item-value="value"
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>

            <ConfigField
              label="使用限制权限（黑白名单）"
              description="与左侧「使用限制」页中的黑白名单实时同步。"
            >
              <v-select
                v-model="addDialog.access"
                :items="ACCESS_OPTIONS"
                item-title="title"
                item-value="value"
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>
          </div>
        </v-card-text>
        <v-card-actions class="ig-dialog-actions">
          <v-spacer />
          <v-btn variant="text" @click="addDialog.open = false">
            {{ t("config.common.cancel", "取消") }}
          </v-btn>
          <v-btn
            color="primary"
            variant="tonal"
            :loading="busy"
            :disabled="!canSubmitAddDialog"
            @click="submitAddDialog"
          >
            {{ t("config.common.confirm", "确定") }}
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Reset All Models Confirmation Dialog -->
    <v-dialog v-model="confirmResetAll" max-width="460">
      <v-card class="ig-dialog-card">
        <div class="ig-dialog-head">
          <h3 class="ig-dialog-title">
            {{ t("config.sessions.resetAllTitle", "重置所有会话模型") }}
          </h3>
          <v-btn
            icon="$close"
            variant="text"
            size="small"
            @click="confirmResetAll = false"
          />
        </div>
        <v-card-text class="ig-dialog-body">
          {{
            t(
              "config.sessions.resetAllConfirm",
              "确定清除全部 {count} 个会话的独立模型绑定，让它们统一跟随全局默认模型吗？此操作不会影响黑白名单设置。",
              { count: overrideCount },
            )
          }}
        </v-card-text>
        <v-card-actions class="ig-dialog-actions">
          <v-spacer />
          <v-btn variant="text" @click="confirmResetAll = false">
            {{ t("config.common.cancel", "取消") }}
          </v-btn>
          <v-btn
            color="error"
            variant="tonal"
            :loading="busy"
            @click="resetAllSessions"
          >
            {{ t("config.sessions.resetAll", "全部恢复默认模型") }}
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { computed, inject, reactive, ref, watch } from "vue";
import { apiPost } from "../../api";
import { t } from "../../i18n";
import ConfigField from "./ConfigField.vue";

const ACCESS_OPTIONS = [
  { value: "normal", title: "正常（受全局限流与额度约束）" },
  { value: "whitelist", title: "白名单（跳过黑名单、频率限制与每日额度）" },
  { value: "blacklist", title: "黑名单（禁止使用生图功能）" },
];

const props = defineProps({
  knownSessions: { type: Array, default: () => [] },
  availableModels: { type: Array, default: () => [] },
  currentModel: { type: String, default: "" },
});

const emit = defineEmits(["sessions-updated", "global-model-switched"]);
const notify = inject("notify", () => {});

const keyword = ref("");
const filterMode = ref("all");
const busy = ref(false);
const busyUmo = ref("");
const switchingGlobal = ref(false);
const confirmResetAll = ref(false);
const selectedUmos = ref([]);
const batchModel = ref("");

const addDialog = reactive({
  open: false,
  umo: "",
  model: "",
  access: "normal",
});

const selectedUmoSet = computed(() => new Set(selectedUmos.value));

const overrideCount = computed(
  () => props.knownSessions.filter((item) => item.is_override).length,
);
const blacklistCount = computed(
  () => props.knownSessions.filter((item) => item.is_blacklisted).length,
);
const whitelistCount = computed(
  () => props.knownSessions.filter((item) => item.is_whitelisted).length,
);
const activeTodayCount = computed(
  () => props.knownSessions.filter((item) => (item.today_used || 0) > 0).length,
);
const totalTodayUsed = computed(() =>
  props.knownSessions.reduce((sum, item) => sum + (item.today_used || 0), 0),
);
const invalidCount = computed(
  () =>
    props.knownSessions.filter(
      (item) => item.is_override && !item.is_override_valid,
    ).length,
);

const filterTabs = computed(() => [
  { value: "all", label: `全部 (${props.knownSessions.length})` },
  { value: "override", label: `独立模型 (${overrideCount.value})` },
  { value: "blacklist", label: `黑名单 (${blacklistCount.value})` },
  { value: "whitelist", label: `白名单 (${whitelistCount.value})` },
  { value: "usage", label: `今日有用量 (${activeTodayCount.value})` },
]);

const batchModelOptions = computed(() => [
  { title: "恢复跟随全局默认", value: "" },
  ...props.availableModels.map((model) => ({ title: model, value: model })),
]);

const filteredSessions = computed(() => {
  const q = keyword.value.trim().toLowerCase();
  return props.knownSessions.filter((item) => {
    if (filterMode.value === "override" && !item.is_override) {
      return false;
    }
    if (filterMode.value === "blacklist" && !item.is_blacklisted) {
      return false;
    }
    if (filterMode.value === "whitelist" && !item.is_whitelisted) {
      return false;
    }
    if (filterMode.value === "usage" && !(item.today_used > 0)) {
      return false;
    }
    if (!q) {
      return true;
    }
    return [
      item.display_name,
      item.umo,
      item.platform,
      item.message_type,
      item.session_model,
      item.effective_model,
    ]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });
});

const allFilteredSelected = computed(
  () =>
    filteredSessions.value.length > 0 &&
    filteredSessions.value.every((item) => selectedUmoSet.value.has(item.umo)),
);

const someFilteredSelected = computed(() =>
  filteredSessions.value.some((item) => selectedUmoSet.value.has(item.umo)),
);

const canSubmitAddDialog = computed(
  () =>
    Boolean(addDialog.umo.trim()) &&
    (Boolean(addDialog.model) || addDialog.access !== "normal"),
);

// Prune selection when session list changes
watch(
  () => props.knownSessions,
  (list) => {
    const valid = new Set(list.map((item) => item.umo));
    selectedUmos.value = selectedUmos.value.filter((umo) => valid.has(umo));
  },
);

function isQuotaReached(session) {
  return (
    Boolean(session.daily_limit_enabled) &&
    !session.is_whitelisted &&
    typeof session.daily_limit === "number" &&
    (session.today_used || 0) >= session.daily_limit
  );
}

function toggleSelectUmo(umo) {
  const next = new Set(selectedUmos.value);
  if (next.has(umo)) {
    next.delete(umo);
  } else {
    next.add(umo);
  }
  selectedUmos.value = [...next];
}

function toggleSelectAllFiltered() {
  const next = new Set(selectedUmos.value);
  if (allFilteredSelected.value) {
    for (const item of filteredSessions.value) {
      next.delete(item.umo);
    }
  } else {
    for (const item of filteredSessions.value) {
      next.add(item.umo);
    }
  }
  selectedUmos.value = [...next];
}

function formatMessageType(raw) {
  const lowered = String(raw || "").toLowerCase();
  if (lowered.includes("group")) {
    return t("config.sessions.group", "群聊");
  }
  if (lowered.includes("friend") || lowered.includes("private")) {
    return t("config.sessions.private", "私聊");
  }
  return raw || "会话";
}

function sessionSelectItems(session) {
  const defaultLabel = props.currentModel
    ? t("config.sessions.followGlobalWithName", "跟随全局默认 ({model})", {
        model: props.currentModel,
      })
    : t("config.sessions.followGlobal", "跟随全局默认");
  const items = [{ title: defaultLabel, value: "" }];
  const seen = new Set([""]);
  for (const model of props.availableModels) {
    items.push({ title: model, value: model });
    seen.add(model);
  }
  if (session.session_model && !seen.has(session.session_model)) {
    items.push({
      title: `${session.session_model} (${t("config.sessions.invalidShort", "已失效")})`,
      value: session.session_model,
    });
  }
  return items;
}

async function switchGlobalModel(model) {
  if (!model || model === props.currentModel) {
    return;
  }
  switchingGlobal.value = true;
  try {
    await apiPost("page/model", { model });
    notify(
      t("config.sessions.globalSwitched", "全局默认模型已切换: {model}", {
        model,
      }),
    );
    emit("global-model-switched", model);
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    switchingGlobal.value = false;
  }
}

async function setSessionModel(umo, model) {
  busyUmo.value = umo;
  try {
    const result = await apiPost("page/session-models", {
      action: model ? "set" : "delete",
      umo,
      model: model || "",
    });
    emit("sessions-updated", result);
    notify(
      model
        ? t("config.sessions.boundSuccess", "会话模型已切换: {model}", { model })
        : t("config.sessions.resetSuccess", "会话已恢复跟随全局默认"),
    );
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    busyUmo.value = "";
  }
}

async function setSingleAccess(umo, mode) {
  busyUmo.value = umo;
  try {
    const result = await apiPost("page/session-models", {
      action: "batch_access",
      umos: [umo],
      mode,
    });
    emit("sessions-updated", result);
    const msgMap = {
      blacklist: "已加入黑名单",
      whitelist: "已加入白名单",
      normal: "已恢复普通权限",
      safety_whitelist_add: "已加入安全审核白名单",
      safety_whitelist_remove: "已取消安全审核白名单",
    };
    notify(msgMap[mode] || "权限已更新");
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    busyUmo.value = "";
  }
}

async function resetSingleUsage(umo) {
  busyUmo.value = umo;
  try {
    const result = await apiPost("page/session-models", {
      action: "batch_reset_usage",
      umos: [umo],
    });
    emit("sessions-updated", result);
    notify("已清零该会话今日用量与冷却");
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    busyUmo.value = "";
  }
}

async function applyBatchModel() {
  if (!selectedUmos.value.length) {
    return;
  }
  busy.value = true;
  try {
    const result = await apiPost("page/session-models", {
      action: "batch_set_model",
      umos: selectedUmos.value,
      model: batchModel.value || "",
    });
    emit("sessions-updated", result);
    notify(
      batchModel.value
        ? `已为 ${selectedUmos.value.length} 个会话批量切换模型: ${batchModel.value}`
        : `已将 ${selectedUmos.value.length} 个会话恢复跟随全局默认`,
    );
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    busy.value = false;
  }
}

async function applyBatchAccess(mode) {
  if (!selectedUmos.value.length) {
    return;
  }
  busy.value = true;
  try {
    const result = await apiPost("page/session-models", {
      action: "batch_access",
      umos: selectedUmos.value,
      mode,
    });
    emit("sessions-updated", result);
    const labelMap = {
      blacklist: "加入黑名单",
      whitelist: "加入白名单",
      normal: "恢复普通权限",
      safety_whitelist_add: "加入安全审核白名单",
      safety_whitelist_remove: "移出安全审核白名单",
    };
    notify(`已对 ${selectedUmos.value.length} 个会话执行：${labelMap[mode]}`);
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    busy.value = false;
  }
}

async function applyBatchResetUsage() {
  if (!selectedUmos.value.length) {
    return;
  }
  busy.value = true;
  try {
    const result = await apiPost("page/session-models", {
      action: "batch_reset_usage",
      umos: selectedUmos.value,
    });
    emit("sessions-updated", result);
    notify(`已清零 ${selectedUmos.value.length} 个会话的今日用量与冷却`);
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    busy.value = false;
  }
}

function openAddDialog() {
  addDialog.umo = "";
  addDialog.model = props.availableModels[0] || "";
  addDialog.access = "normal";
  addDialog.open = true;
}

async function submitAddDialog() {
  const umo = addDialog.umo.trim();
  if (!umo) {
    return;
  }
  busy.value = true;
  try {
    let latestResult = null;
    if (addDialog.model) {
      latestResult = await apiPost("page/session-models", {
        action: "set",
        umo,
        model: addDialog.model,
      });
    }
    if (addDialog.access !== "normal") {
      latestResult = await apiPost("page/session-models", {
        action: "batch_access",
        umos: [umo],
        mode: addDialog.access,
      });
    }
    if (latestResult) {
      emit("sessions-updated", latestResult);
    }
    addDialog.open = false;
    notify("会话规则已添加并生效");
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    busy.value = false;
  }
}

async function clearInvalid() {
  busy.value = true;
  try {
    const result = await apiPost("page/session-models", {
      action: "clear_invalid",
    });
    emit("sessions-updated", result);
    notify(t("config.sessions.invalidCleared", "已清理失效的会话模型绑定"));
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    busy.value = false;
  }
}

async function resetAllSessions() {
  busy.value = true;
  try {
    const result = await apiPost("page/session-models", {
      action: "reset_all",
    });
    emit("sessions-updated", result);
    confirmResetAll.value = false;
    notify(t("config.sessions.resetAllSuccess", "全部会话已恢复跟随全局默认"));
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.cfg-stack {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.cfg-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 20px;
}

.cfg-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.cfg-dialog-stack {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.summary-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}

.summary-tile {
  padding: 14px 16px;
  border-radius: 14px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
}

.summary-tile__label {
  font-size: 13px;
  color: var(--stats-muted);
}

.summary-tile__value {
  margin-top: 6px;
  font-size: 24px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1.15;
}

.summary-tile__value--primary {
  color: rgb(var(--v-theme-primary));
}

.summary-tile__sep {
  margin: 0 5px;
  color: var(--stats-subtle);
  font-weight: 500;
}

.text-error {
  color: rgb(var(--v-theme-error));
}

.text-success {
  color: rgb(var(--v-theme-success));
}

.global-default-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  flex-wrap: wrap;
  padding: 18px 20px;
  border-radius: 16px;
  background: var(--stats-soft);
  margin-bottom: 20px;
}

.global-default-bar__label {
  font-size: 15.5px;
  font-weight: 650;
}

.global-default-bar__hint {
  font-size: 13.5px;
  color: var(--stats-muted);
  margin-top: 4px;
}

.global-default-bar__select {
  min-width: 280px;
  max-width: 400px;
  flex: 1 1 280px;
}

.session-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.session-toolbar__search {
  flex: 1 1 280px;
  max-width: 440px;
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

.batch-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 14px 16px;
  border-radius: 14px;
  border: 1px solid rgba(var(--v-theme-primary), 0.35);
  background: rgba(var(--v-theme-primary), 0.05);
  margin-bottom: 16px;
}

.batch-bar__group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.batch-bar__label {
  font-size: 13px;
  font-weight: 600;
  color: var(--stats-muted);
  white-space: nowrap;
}

.batch-bar__select {
  min-width: 210px;
  max-width: 280px;
}

.batch-bar__divider {
  width: 1px;
  height: 26px;
  background: var(--stats-border-strong);
}

.session-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.session-row {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  flex-wrap: wrap;
  padding: 16px 18px;
  border-radius: 14px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.session-row--override {
  border-color: rgba(var(--v-theme-primary), 0.36);
}

.session-row--blacklisted {
  border-color: rgba(var(--v-theme-error), 0.4);
  background: rgba(var(--v-theme-error), 0.025);
}

.session-row--whitelisted {
  border-color: rgba(var(--v-theme-success), 0.38);
}

.session-row--selected {
  box-shadow: 0 0 0 2px rgba(var(--v-theme-primary), 0.2);
}

.session-row__check {
  padding-top: 2px;
  flex-shrink: 0;
}

.session-row__main {
  flex: 1 1 280px;
  min-width: 0;
}

.session-row__head {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
}

.session-row__name {
  font-size: 15.5px;
  font-weight: 650;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 280px;
}

.session-row__umo {
  margin-top: 5px;
  font-size: 13px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  color: var(--stats-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-row__usage {
  margin-top: 9px;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.usage-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: 8px;
  font-size: 12.5px;
  background: rgba(var(--v-theme-on-surface), 0.055);
  color: var(--stats-muted);
}

.usage-pill--active {
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.usage-pill--over {
  background: var(--stats-error-soft);
  color: rgb(var(--v-theme-error));
}

.usage-meta {
  font-size: 12.5px;
  color: var(--stats-subtle);
}

.usage-reset-link {
  border: 0;
  background: transparent;
  padding: 2px 6px;
  border-radius: 6px;
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 600;
  color: rgb(var(--v-theme-primary));
  cursor: pointer;
}

.usage-reset-link:hover:not(:disabled) {
  background: var(--stats-soft);
}

.session-row__controls {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1 1 320px;
  max-width: 420px;
}

.session-row__model-box {
  display: flex;
  align-items: center;
  gap: 6px;
}

.session-row__select {
  flex: 1 1 auto;
}

.session-row__access {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.access-wrap {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.access-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--stats-muted);
  white-space: nowrap;
}

.access-segment {
  display: inline-flex;
  padding: 3px;
  border-radius: 10px;
  border: 1px solid var(--stats-border);
  background: rgba(var(--v-theme-on-surface), 0.03);
  gap: 2px;
}

.access-btn {
  border: 0;
  border-radius: 7px;
  padding: 4px 11px;
  background: transparent;
  color: var(--stats-muted);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition:
    background-color 0.14s ease,
    color 0.14s ease;
}

.access-btn:hover:not(:disabled) {
  color: var(--stats-text);
}

.access-btn--normal {
  background: var(--stats-card);
  color: var(--stats-text);
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
}

.access-btn--whitelist {
  background: var(--stats-success-soft);
  color: rgb(var(--v-theme-success));
}

.access-btn--blacklist {
  background: var(--stats-error-soft);
  color: rgb(var(--v-theme-error));
}

.safety-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 10px;
  border-radius: 9px;
  border: 1px solid var(--stats-border);
  background: transparent;
  color: var(--stats-muted);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}

.safety-toggle-btn--on {
  border-color: rgba(var(--v-theme-primary), 0.4);
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.session-badge {
  display: inline-flex;
  align-items: center;
  height: 24px;
  padding: 0 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  background: rgba(var(--v-theme-on-surface), 0.07);
  color: var(--stats-muted);
}

.session-badge--primary {
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.session-badge--warning {
  background: var(--stats-warning-soft);
  color: rgb(var(--v-theme-warning));
}

.session-badge--error {
  background: var(--stats-error-soft);
  color: rgb(var(--v-theme-error));
}

.session-badge--success {
  background: var(--stats-success-soft);
  color: rgb(var(--v-theme-success));
}

.session-badge--info {
  background: rgba(var(--v-theme-info), 0.14);
  color: rgb(var(--v-theme-secondary));
}

.session-badge--muted {
  opacity: 0.85;
}

.quota-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 18px;
}

.quota-card {
  padding: 20px;
  border-radius: 16px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
}

.quota-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.quota-card__subswitch {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--stats-border);
}
</style>
