<template>
  <div>
    <div class="section-toolbar">
      <div>
        <h2 class="section-title">{{ t("tasks.title", "任务队列") }}</h2>
        <div class="section-subtitle">
          {{
            t(
              "tasks.count",
              "共 {total} 条，当前第 {page}/{pages} 页",
              countText,
            )
          }}
        </div>
      </div>
      <div class="range-switch" role="group">
        <button
          v-for="option in statusOptions"
          :key="option.value"
          type="button"
          class="range-chip"
          :class="{ active: filters.status === option.value }"
          @click="selectStatus(option.value)"
        >
          {{ option.title }}
        </button>
      </div>
    </div>

    <div class="tasks-grid">
      <div class="tasks-list-slot">
        <section class="stat-card panel-card tasks-list-panel">
          <div class="filter-grid">
            <FormField
              kind="text-field"
              v-model="filters.keyword"
              :placeholder="
                t(
                  'tasks.keywordPlaceholder',
                  '任务 ID / 提示词 / 预设 / 人设 / 模型 / UMO',
                )
              "
              density="compact"
              variant="outlined"
              hide-details
              clearable
              prepend-inner-icon="$search"
              class="filter-keyword"
              @update:model-value="debouncedReload"
            />
            <FormField
              kind="select"
              v-model="filters.source"
              :items="sourceOptions"
              density="compact"
              variant="outlined"
              hide-details
              @update:model-value="reload(true)"
            />
            <FormField
              kind="select"
              v-model="filters.model"
              :items="modelOptions"
              density="compact"
              variant="outlined"
              hide-details
              @update:model-value="reload(true)"
            />
            <FormField
              kind="select"
              v-model="filters.days"
              :items="dayOptions"
              density="compact"
              variant="outlined"
              hide-details
              @update:model-value="reload(true)"
            />
            <FormField
              kind="select"
              v-model="filters.limit"
              :items="[10, 30, 50, 100]"
              density="compact"
              variant="outlined"
              hide-details
              @update:model-value="reload(true)"
            />
          </div>

          <div class="task-list stats-scroll">
            <div v-if="!tasks.length">
              <EmptyState
                :loading="loading"
                :filtered="
                  !!(
                    filters.keyword ||
                    filters.model ||
                    filters.days ||
                    filters.source ||
                    filters.status !== 'all'
                  )
                "
                :text="t('tasks.empty', '暂无任务')"
              />
            </div>
            <div v-else class="task-rows">
              <button
                v-for="task in tasks"
                :key="task.task_id"
                type="button"
                class="task-row"
                :class="{ 'task-row--active': task.task_id === selectedId }"
                @click="selectTask(task.task_id)"
              >
                <span
                  class="task-dot"
                  :style="{ background: statusCssColor(task.status) }"
                />
                <span class="task-row__main">
                  <span class="task-row__title">
                    {{ task.prompt_summary || task.task_id }}
                  </span>
                  <span class="task-row__meta">
                    <span class="mono">{{ task.task_id }}</span>
                    <span class="dot-sep">·</span>
                    <span>{{ task.model || "--" }}</span>
                    <span class="dot-sep">·</span>
                    <span>{{ formatDateTime(task.created_at) }}</span>
                  </span>
                </span>
                <span class="task-row__side">
                  <span class="task-row__count">
                    {{ task.result_count || 0 }}/{{ task.requested_count || 0 }}
                  </span>
                  <span
                    class="task-row__status"
                    :style="{ color: statusCssColor(task.status) }"
                  >
                    {{ statusLabel(task.status) }}
                  </span>
                </span>
              </button>
            </div>
          </div>

          <div class="pager-bar">
            <v-btn
              variant="text"
              size="small"
              :disabled="offset <= 0"
              @click="reload(false, -1)"
            >
              {{ t("tasks.prevPage", "上一页") }}
            </v-btn>
            <span class="pager-info">
              {{ t("tasks.pageInfo", "第 {page} / {pages} 页", countText) }}
            </span>
            <v-btn
              variant="text"
              size="small"
              :disabled="offset + filters.limit >= total"
              @click="reload(false, 1)"
            >
              {{ t("tasks.nextPage", "下一页") }}
            </v-btn>
          </div>
        </section>
      </div>

      <section class="stat-card panel-card tasks-detail-panel">
        <div class="card-head compact">
          <div class="section-title">{{ t("detail.title", "任务详情") }}</div>
          <div v-if="detail" class="detail-head-actions">
            <span
              class="status-chip"
              :style="{ color: statusCssColor(detail.status) }"
            >
              <span
                class="task-dot"
                :style="{ background: statusCssColor(detail.status) }"
              />
              {{ statusLabel(detail.status) }}
            </span>
            <v-btn
              v-if="detail.active"
              variant="tonal"
              color="error"
              size="small"
              prepend-icon="$stop"
              @click="cancelSelected"
            >
              {{ t("detail.cancel", "取消任务") }}
            </v-btn>
          </div>
        </div>
        <div
          v-if="detail?.remote_jobs && Object.keys(detail.remote_jobs).length"
          class="mb-3"
        >
          <div
            v-for="(job, index) in detail.remote_jobs"
            :key="index"
            class="section-subtitle"
          >
            远端 #{{ index }} · {{ job.stage }}
            <span v-if="job.position != null">
              · 排队位置 {{ job.position }}</span
            >
            <span v-if="job.progress != null"> · 进度 {{ job.progress }}</span>
            <span v-if="job.eta != null"> · 预计剩余 {{ job.eta }} 秒</span>
          </div>
        </div>

        <div v-if="!detail" class="detail-empty">
          <span class="detail-empty__icon">
            <v-icon icon="$image" size="24" />
          </span>
          <div class="detail-empty__title">
            {{ t("detail.emptyTitle", "选择一个任务查看详情") }}
          </div>
          <div class="detail-empty__desc">
            {{
              t(
                "detail.emptyDescription",
                "任务结果、错误信息和下载入口会显示在这里。",
              )
            }}
          </div>
        </div>

        <div v-else class="detail-body">
          <div class="detail-head">
            <span class="mono detail-id">{{ detail.task_id }}</span>
            <span class="detail-time">{{
              formatDateTime(detail.created_at)
            }}</span>
          </div>

          <div class="prompt-block">
            <div class="prompt-label">{{ t("form.prompt", "提示词") }}</div>
            <div class="prompt-text">
              {{ promptExpanded ? promptText : promptPreview }}
            </div>
            <v-btn
              v-if="hasMorePrompt"
              variant="text"
              size="x-small"
              color="primary"
              class="px-0 mt-1"
              @click="promptExpanded = !promptExpanded"
            >
              {{
                promptExpanded
                  ? t("detail.collapsePrompt", "收起提示词")
                  : t("detail.expandPrompt", "展开完整提示词")
              }}
            </v-btn>
            <template v-if="detail?.optimized_prompt">
              <div class="prompt-label mt-3">NovelAI 优化后提示词</div>
              <div class="prompt-text">{{ detail.optimized_prompt }}</div>
            </template>
            <template v-if="taskNegative != null">
              <div class="prompt-label mt-3">负面提示词</div>
              <div class="prompt-text">{{ taskNegative || "已清空" }}</div>
            </template>
            <p v-if="detail.native_size">请求尺寸 · {{ detail.native_size }}</p>
            <template v-for="item in detail.items" :key="item.index">
              <div v-for="(attempt, index) in item.attempts" :key="index">
                <span>{{ attempt.model }} · {{ attempt.state }}</span>
                <span v-if="attempt.output_sizes?.length">
                  · 实际出图 {{ attempt.output_sizes.join("、") }}</span
                >
                <span
                  v-if="
                    attempt.negative_prompt != null &&
                    attempt.negative_prompt !== taskNegative
                  "
                >
                  · 负面提示词 {{ attempt.negative_prompt || "已清空" }}</span
                >
                <span v-for="(v, k) in attempt.parameters" :key="k">
                  · {{ k }} {{ v }}</span
                >
              </div>
            </template>
            <p v-for="(value, key) in detail.effective_parameters" :key="key">
              {{ key }} · {{ value }}
            </p>
            <v-btn
              v-if="!promptSummaryOnly"
              variant="text"
              @click="emit('generate', detail)"
              >带入生成页</v-btn
            >
            <div v-if="promptSummaryOnly" class="detail-note mt-1">
              {{
                t(
                  "detail.promptNotStored",
                  "历史记录未保存完整提示词，仅能显示摘要",
                )
              }}
            </div>
          </div>

          <v-progress-linear
            v-if="detail.active"
            :model-value="detail.progress_percent || 0"
            color="primary"
            height="5"
            rounded
            class="my-4"
          />

          <div class="detail-meta-grid">
            <div class="detail-meta">
              <div class="detail-meta__label">
                {{ t("detail.model", "模型") }}
              </div>
              <div class="detail-meta__value">{{ detail.model || "--" }}</div>
            </div>
            <div v-if="detail.route_id" class="detail-meta">
              <div class="detail-meta__label">
                {{ t("detail.route", "自动路由") }}
              </div>
              <div class="detail-meta__value mono">
                @route/{{ detail.route_id }}
              </div>
            </div>
            <div class="detail-meta">
              <div class="detail-meta__label">
                {{ t("detail.source", "任务来源") }}
              </div>
              <div class="detail-meta__value">{{ detail.source || "--" }}</div>
            </div>
            <div class="detail-meta">
              <div class="detail-meta__label">
                {{ t("detail.duration", "耗时") }}
              </div>
              <div class="detail-meta__value">
                {{ formatDuration(detail.duration_seconds) }}
              </div>
            </div>
            <div class="detail-meta">
              <div class="detail-meta__label">
                {{ t("form.aspectRatio", "宽高比") }}
              </div>
              <div class="detail-meta__value">
                {{ detail.aspect_ratio || "--" }}
              </div>
            </div>
            <div class="detail-meta">
              <div class="detail-meta__label">
                {{ t("form.resolution", "分辨率") }}
              </div>
              <div class="detail-meta__value">
                {{ detail.resolution || "--" }}
              </div>
            </div>
            <div class="detail-meta">
              <div class="detail-meta__label">
                {{ t("detail.requested", "请求数量") }}
              </div>
              <div class="detail-meta__value">
                {{ detail.result_count || 0 }} /
                {{ detail.requested_count || 0 }}
              </div>
            </div>
            <div class="detail-meta">
              <div class="detail-meta__label">
                {{ t("detail.references", "参考图") }}
              </div>
              <div class="detail-meta__value">
                {{ detail.reference_image_count || 0 }}
              </div>
            </div>
            <div class="detail-meta detail-meta--wide">
              <div class="detail-meta__label">
                {{ t("detail.userOrigin", "用户 UMO") }}
              </div>
              <div class="detail-meta__value mono">
                {{ detail.unified_msg_origin || "--" }}
              </div>
            </div>
            <div
              v-if="detail.template_summary"
              class="detail-meta detail-meta--wide"
            >
              <div class="detail-meta__label">
                {{ t("detail.template", "模板") }}
              </div>
              <div class="detail-meta__value">
                {{ detail.template_summary }}
              </div>
            </div>
          </div>

          <v-alert
            v-if="detail.error"
            type="error"
            variant="tonal"
            density="comfortable"
            rounded="lg"
            class="mt-4"
          >
            <div
              class="error-text"
              :class="{ 'error-text--clamped': !errorExpanded }"
            >
              {{ detail.error }}
            </div>
            <v-btn
              v-if="isLongError(detail.error)"
              variant="text"
              size="x-small"
              color="error"
              class="px-0 mt-1"
              @click="errorExpanded = !errorExpanded"
            >
              {{
                errorExpanded
                  ? t("detail.collapseError", "收起错误")
                  : t("detail.viewError", "查看完整错误")
              }}
            </v-btn>
          </v-alert>

          <div class="sub-section">
            <div class="sub-section__head">
              <span class="sub-section__title">
                {{ t("detail.results", "生成结果") }}
              </span>
              <span class="sub-section__count">
                {{ detail.result_images?.length || 0 }}
              </span>
            </div>
            <div v-if="!detail.result_images?.length" class="detail-note">
              {{ t("detail.noResults", "暂无生成结果") }}
            </div>
            <div v-else class="result-grid">
              <div
                v-for="image in detail.result_images"
                :key="image.index"
                class="result-cell"
              >
                <div
                  class="thumb"
                  :class="{ 'thumb--empty': !image.available }"
                  @click="image.available && openImage(image)"
                >
                  <img
                    v-if="previewSrc(detail.task_id, image.index)"
                    :src="previewSrc(detail.task_id, image.index)"
                    alt=""
                  />
                  <span v-else class="detail-note text-center pa-1">
                    {{ t("detail.previewUnavailable", "暂无预览") }}
                  </span>
                </div>
                <div class="result-cell__bar">
                  <span class="detail-note">#{{ image.index }}</span>
                  <v-btn
                    icon="$download"
                    size="x-small"
                    variant="text"
                    :disabled="!image.available"
                    @click="downloadImage(image)"
                  />
                </div>
              </div>
            </div>
          </div>

          <div class="sub-section">
            <div class="sub-section__head">
              <span class="sub-section__title">
                {{ t("detail.items", "子任务") }}
              </span>
            </div>
            <div v-if="!detail.items?.length" class="detail-note">
              {{ t("detail.noItems", "暂无子任务详情") }}
            </div>
            <div v-else class="table-wrap">
              <table class="subtask-table">
                <thead>
                  <tr>
                    <th class="text-left">#</th>
                    <th class="text-left">{{ t("detail.items", "子任务") }}</th>
                    <th class="text-left">
                      {{ t("detail.results", "生成结果") }}
                    </th>
                    <th class="text-left">{{ t("detail.error", "错误") }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in detail.items" :key="item.index">
                    <td class="mono">{{ item.index }}</td>
                    <td>
                      <span
                        class="status-chip status-chip--inline"
                        :style="{ color: statusCssColor(item.status) }"
                      >
                        <span
                          class="task-dot"
                          :style="{ background: statusCssColor(item.status) }"
                        />
                        {{ statusLabel(item.status) }}
                      </span>
                    </td>
                    <td class="mono">{{ item.result_count }}</td>
                    <td class="error-cell">
                      <span v-if="!item.error" class="detail-note">--</span>
                      <template v-else>
                        <span
                          class="error-text"
                          :class="{
                            'error-text--clamped': !itemExpanded[item.index],
                          }"
                        >
                          {{ item.error }}
                        </span>
                        <v-btn
                          v-if="isLongError(item.error)"
                          variant="text"
                          size="x-small"
                          color="primary"
                          class="px-1"
                          @click="
                            itemExpanded[item.index] = !itemExpanded[item.index]
                          "
                        >
                          {{
                            itemExpanded[item.index]
                              ? t("detail.collapseError", "收起错误")
                              : t("detail.viewError", "查看完整错误")
                          }}
                        </v-btn>
                      </template>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>

  <ImageLightbox
    v-model="lightbox.open"
    :src="lightbox.src"
    :title="lightbox.title"
    :download-endpoint="lightbox.downloadEndpoint"
    :download-text="t('detail.download', '下载图片')"
    :close-text="t('lightbox.close', '关闭')"
    :empty-text="t('detail.previewUnavailable', '暂无预览')"
    @download="downloadLightbox"
  />
</template>

<script setup>
import EmptyState from "../components/common/EmptyState.vue";
import {
  computed,
  inject,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from "vue";
import { apiGet, apiPost, downloadFile } from "../api";
import { t } from "../i18n";
import {
  formatDateTime,
  formatDuration,
  statusCssColor,
  statusLabel,
} from "../utils";
import { previewKey, usePreview } from "../usePreview";
import ImageLightbox from "../components/ImageLightbox.vue";

const props = defineProps({
  refreshKey: { type: Number, default: 0 },
  pendingTaskId: { type: String, default: "" },
});

const emit = defineEmits(["consumePendingTask", "generate"]);
const notify = inject("notify", () => {});
const { cache, loadPreview } = usePreview();

const filters = reactive({
  keyword: "",
  status: "all",
  source: "",
  model: "",
  days: 0,
  limit: 30,
});

const tasks = ref([]);
const total = ref(0);
const offset = ref(0);
const loading = ref(false);
const availableModels = ref([]);
const availableSources = ref([]);
const selectedId = ref("");
const detail = ref(null);
const promptExpanded = ref(false);
const errorExpanded = ref(false);
const itemExpanded = reactive({});
const lightbox = reactive({
  open: false,
  src: "",
  title: "",
  downloadEndpoint: "",
  filename: "",
});

let pollTimer = null;
let searchTimer = null;
let pendingReload = null;
let preserveSelection = false;

const statusOptions = computed(() => [
  { title: t("filter.all", "全部"), value: "all" },
  { title: t("filter.active", "进行中"), value: "active" },
  { title: t("status.queued", "排队中"), value: "queued" },
  { title: t("status.running", "生成中"), value: "running" },
  { title: t("status.succeeded", "已完成"), value: "succeeded" },
  { title: t("status.failed", "失败"), value: "failed" },
  { title: t("status.cancelled", "已取消"), value: "cancelled" },
]);

const sourceOptions = computed(() => [
  { title: t("tasks.sourceAll", "全部来源"), value: "" },
  ...availableSources.value.map((source) => ({ title: source, value: source })),
]);

const modelOptions = computed(() => [
  { title: t("tasks.modelAll", "全部模型"), value: "" },
  ...availableModels.value.map((model) => ({ title: model, value: model })),
]);

const dayOptions = computed(() => [
  { title: t("gallery.daysAll", "全部时间"), value: 0 },
  { title: t("gallery.days1", "近 1 天"), value: 1 },
  { title: t("gallery.days7", "近 7 天"), value: 7 },
  { title: t("gallery.days30", "近 30 天"), value: 30 },
]);

const pages = computed(() =>
  Math.max(1, Math.ceil(total.value / Math.max(1, filters.limit))),
);

const countText = computed(() => ({
  total: total.value,
  page: Math.floor(offset.value / Math.max(1, filters.limit)) + 1,
  pages: pages.value,
}));

const PROMPT_PREVIEW_CHARS = 160;

// The stored summary is a truncated one-liner (and can be longer than a short
// prompt), so the preview is always derived from the prompt itself.
const taskNegative = computed(
  () =>
    detail.value?.effective_negative_prompt ?? detail.value?.negative_prompt,
);
const promptText = computed(() =>
  (detail.value?.prompt || detail.value?.prompt_summary || "").trim(),
);
const promptPreview = computed(() =>
  promptText.value.length > PROMPT_PREVIEW_CHARS
    ? `${promptText.value.slice(0, PROMPT_PREVIEW_CHARS)}…`
    : promptText.value,
);
const hasMorePrompt = computed(
  () => promptText.value.length > PROMPT_PREVIEW_CHARS,
);
// Older records predate prompt persistence and only kept the summary.
const promptSummaryOnly = computed(
  () =>
    !String(detail.value?.prompt || "").trim() &&
    !!String(detail.value?.prompt_summary || "").trim(),
);

const previewSrc = (taskId, index) =>
  cache[previewKey(taskId, index)]?.data_url || "";

// Provider error bodies are long; the detail panel collapses them to one line
// until asked for the full text.
const ERROR_PREVIEW_CHARS = 40;

function isLongError(text) {
  return String(text || "").trim().length > ERROR_PREVIEW_CHARS;
}

function selectStatus(nextStatus) {
  if (filters.status === nextStatus) {
    return;
  }
  filters.status = nextStatus;
  reload(true);
}

function debouncedReload() {
  if (searchTimer) {
    window.clearTimeout(searchTimer);
  }
  searchTimer = window.setTimeout(() => reload(true), 300);
}

async function reload(resetOffset, pageDelta = 0) {
  if (loading.value) {
    pendingReload = { resetOffset, pageDelta };
    return;
  }
  if (resetOffset) {
    offset.value = 0;
  } else if (pageDelta) {
    offset.value = Math.max(0, offset.value + pageDelta * filters.limit);
  }
  loading.value = true;
  try {
    const result = await apiGet("page/tasks", {
      status: filters.status,
      source: filters.source,
      model: filters.model,
      days: filters.days,
      limit: filters.limit,
      offset: offset.value,
      keyword: (filters.keyword || "").trim(),
    });
    tasks.value = result?.tasks || [];
    total.value = result?.total || 0;
    availableModels.value = result?.models || [];
    availableSources.value = result?.sources || [];
    if (
      !preserveSelection &&
      !tasks.value.some((task) => task.task_id === selectedId.value)
    ) {
      selectedId.value = tasks.value[0]?.task_id || "";
    }
    preserveSelection = false;
    if (selectedId.value) {
      await selectTask(selectedId.value, { silent: true });
    } else {
      detail.value = null;
    }
    syncPolling();
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    loading.value = false;
    if (pendingReload) {
      const next = pendingReload;
      pendingReload = null;
      reload(next.resetOffset, next.pageDelta);
    }
  }
}

async function selectTask(taskId, { silent = false } = {}) {
  if (!taskId) {
    return;
  }
  if (taskId !== selectedId.value) {
    promptExpanded.value = false;
    errorExpanded.value = false;
    for (const key of Object.keys(itemExpanded)) {
      delete itemExpanded[key];
    }
  }
  selectedId.value = taskId;
  try {
    const result = await apiGet(`page/tasks/${encodeURIComponent(taskId)}`);
    if (selectedId.value !== taskId) {
      return;
    }
    detail.value = result?.task || null;
    for (const image of detail.value?.result_images || []) {
      loadPreview(detail.value.task_id, image.index);
    }
    syncPolling();
  } catch (error) {
    if (!silent) {
      notify(error?.message || t("error.generic", "操作失败"), "error");
    }
  }
}

function syncPolling() {
  const hasActive =
    detail.value?.active || tasks.value.some((task) => task.active);
  if (hasActive && !pollTimer) {
    pollTimer = window.setInterval(pollActive, 4000);
  }
  if (!hasActive && pollTimer) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
}

async function pollActive() {
  const result = await apiGet("page/tasks", {
    status: filters.status,
    source: filters.source,
    model: filters.model,
    days: filters.days,
    limit: filters.limit,
    offset: offset.value,
    keyword: (filters.keyword || "").trim(),
  }).catch(() => null);
  if (result) {
    tasks.value = result.tasks || [];
    total.value = result.total || 0;
  }
  if (selectedId.value) {
    const detailResult = await apiGet(
      `page/tasks/${encodeURIComponent(selectedId.value)}`,
    ).catch(() => null);
    if (detailResult?.task) {
      detail.value = detailResult.task;
    }
  }
  syncPolling();
}

async function cancelSelected() {
  if (!detail.value) {
    return;
  }
  try {
    await apiPost(
      `page/tasks/${encodeURIComponent(detail.value.task_id)}/cancel`,
      {},
    );
    notify(t("message.cancelled", "已请求取消任务"));
    await selectTask(detail.value.task_id, { silent: true });
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  }
}

async function openImage(image) {
  lightbox.title = `${detail.value?.task_id || ""} #${image.index}`;
  lightbox.downloadEndpoint = image.download_endpoint;
  lightbox.filename = image.filename || "image.png";
  lightbox.src = previewSrc(detail.value?.task_id, image.index);
  lightbox.open = true;
  const preview = await loadPreview(detail.value.task_id, image.index, {
    priority: true,
  });
  if (preview?.data_url) {
    lightbox.src = preview.data_url;
  }
}

function downloadImage(image) {
  downloadFile(image.download_endpoint, image.filename || "image.png");
}

function downloadLightbox() {
  if (lightbox.downloadEndpoint) {
    downloadFile(lightbox.downloadEndpoint, lightbox.filename);
  }
}

watch(
  () => props.pendingTaskId,
  (taskId) => {
    if (taskId) {
      preserveSelection = true;
      selectTask(taskId);
      emit("consumePendingTask");
    }
  },
);

watch(
  () => props.refreshKey,
  () => reload(true),
);

onMounted(() => {
  if (props.pendingTaskId) {
    preserveSelection = true;
    selectedId.value = props.pendingTaskId;
    emit("consumePendingTask");
  }
  reload(true);
});

onBeforeUnmount(() => {
  if (pollTimer) {
    window.clearInterval(pollTimer);
  }
  if (searchTimer) {
    window.clearTimeout(searchTimer);
  }
});
</script>

<style scoped>
.tasks-grid {
  display: grid;
  grid-template-columns: minmax(360px, 0.94fr) minmax(0, 1.36fr);
  gap: 20px;
  align-items: stretch;
}

.tasks-list-slot {
  position: relative;
  min-width: 0;
  min-height: 580px;
}

.tasks-list-panel {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  padding: 20px;
  overflow: hidden;
}

.tasks-detail-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 580px;
}

.detail-body {
  min-width: 0;
}

.filter-grid {
  flex: none;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--stats-border);
}

.filter-keyword {
  grid-column: 1 / -1;
}

.task-list {
  flex: 1 1 0;
  min-height: 0;
  overflow-y: auto;
  padding: 14px 4px 14px 0;
}

.task-rows {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.task-row {
  position: relative;
  display: flex;
  align-items: center;
  gap: 14px;
  width: 100%;
  padding: 14px 14px;
  border: 1px solid transparent;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.02);
  text-align: left;
  color: inherit;
  font-family: inherit;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    border-color 0.15s ease;
}

.task-row:hover {
  background: rgba(var(--v-theme-on-surface), 0.045);
  border-color: var(--stats-border);
}

.task-row--active {
  background: var(--stats-soft) !important;
  border-color: rgba(var(--v-theme-primary), 0.3) !important;
}

.task-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  flex: none;
}

.task-row__main {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
  flex: 1;
}

.task-row__title {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1.55;
  color: var(--stats-text);
}

.task-row__meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--stats-subtle);
  overflow: hidden;
  white-space: nowrap;
}

.dot-sep {
  opacity: 0.55;
}

.task-row__side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  flex: none;
}

.task-row__count {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--stats-muted);
  font-variant-numeric: tabular-nums;
}

.task-row__status {
  font-size: 12px;
  font-weight: 600;
}

.pager-bar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 14px;
  border-top: 1px solid var(--stats-border);
}

.pager-info {
  font-size: 12px;
  color: var(--stats-subtle);
  font-variant-numeric: tabular-nums;
}

.detail-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 11px;
  border-radius: var(--astrbot-radius-pill);
  background: rgba(var(--v-theme-on-surface), 0.05);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.status-chip--inline {
  padding: 2px 9px;
}

.detail-empty {
  flex: 1 1 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 48px 16px;
}

.detail-empty__icon {
  display: grid;
  place-items: center;
  width: 48px;
  height: 48px;
  border-radius: 14px;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
  margin-bottom: 4px;
}

.detail-empty__title {
  font-size: 15px;
  font-weight: 600;
  color: var(--stats-text);
}

.detail-empty__desc {
  font-size: 13px;
  color: var(--stats-muted);
  text-align: center;
}

.detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.detail-id {
  color: var(--stats-muted);
}

.detail-time,
.detail-note {
  font-size: 12.5px;
  color: var(--stats-subtle);
}

.prompt-block {
  padding: 14px 16px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.035);
  border: 1px solid var(--stats-border);
}

.prompt-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--stats-subtle);
  margin-bottom: 6px;
}

.prompt-text {
  font-size: 14px;
  line-height: 1.65;
  color: var(--stats-text);
  white-space: pre-wrap;
  word-break: break-word;
}

.detail-meta-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px 20px;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--stats-border);
}

.detail-meta--wide {
  grid-column: span 3;
}

.detail-meta__label {
  font-size: 12px;
  color: var(--stats-subtle);
  margin-bottom: 3px;
}

.detail-meta__value {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--stats-text);
  word-break: break-word;
}

.error-text {
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.error-text--clamped {
  display: -webkit-box;
  -webkit-line-clamp: 1;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.sub-section {
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px solid var(--stats-border);
}

.sub-section__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.sub-section__title {
  font-size: 15px;
  font-weight: 650;
  color: var(--stats-text);
}

.sub-section__count {
  font-size: 12px;
  font-weight: 600;
  color: var(--stats-subtle);
  font-variant-numeric: tabular-nums;
}

.result-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(132px, 1fr));
  gap: 12px;
}

.result-cell__bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 2px 0;
}

.table-wrap {
  width: 100%;
  overflow-x: auto;
}

.subtask-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.subtask-table th {
  padding: 9px 10px;
  color: var(--stats-subtle);
  font-size: 12px;
  font-weight: 600;
  border-bottom: 1px solid var(--stats-border);
  white-space: nowrap;
}

.subtask-table td {
  padding: 10px;
  border-bottom: 1px solid var(--stats-border);
  color: var(--stats-text);
  vertical-align: top;
}

.subtask-table tbody tr:last-child td {
  border-bottom: 0;
}

.subtask-table tbody tr:hover td {
  background: rgba(var(--v-theme-on-surface), 0.03);
}

.error-cell {
  color: var(--stats-muted);
}

@media (max-width: 1080px) {
  .tasks-grid {
    grid-template-columns: 1fr;
  }

  .tasks-list-slot {
    position: static;
    min-height: 0;
  }

  .tasks-list-panel {
    position: static;
    inset: auto;
    height: auto;
    overflow: visible;
  }

  .tasks-detail-panel {
    min-height: 0;
  }

  .task-list {
    min-height: 280px;
    max-height: 460px;
  }
}

@media (max-width: 600px) {
  .detail-meta-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .detail-meta--wide {
    grid-column: span 2;
  }
}
</style>
