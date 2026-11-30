<template>
  <div>
    <div class="section-toolbar">
      <div>
        <h2 class="section-title">{{ t("gallery.title", "生成图库") }}</h2>
        <div class="section-subtitle">
          {{ t("gallery.count", "共 {total} 张，可用 {available} 张", countText) }}
          <template v-if="hiddenCount > 0">
            ·
            {{
              t("gallery.hiddenCount", "已隐藏 {count} 张已清理", {
                count: hiddenCount,
              })
            }}
          </template>
        </div>
      </div>

      <div class="range-switch" role="group">
        <button
          v-for="option in dayOptions"
          :key="option.value"
          type="button"
          class="range-chip"
          :class="{ active: filters.days === option.value }"
          @click="selectDays(option.value)"
        >
          {{ option.title }}
        </button>
      </div>
    </div>

    <section class="stat-card panel-card">
      <div class="filter-bar">
        <v-text-field
          v-model="filters.keyword"
          :placeholder="t('gallery.keywordPlaceholder', '任务 ID / 提示词 / 预设 / 模型')"
          density="compact"
          variant="outlined"
          hide-details
          clearable
          prepend-inner-icon="$search"
          class="filter-bar__keyword"
          @update:model-value="debouncedReload"
        />
        <v-select
          v-model="filters.model"
          :items="modelOptions"
          density="compact"
          variant="outlined"
          hide-details
          class="filter-bar__model"
          @update:model-value="reload(true)"
        />
        <v-select
          v-model="filters.limit"
          :items="[24, 48, 96, 150]"
          density="compact"
          variant="outlined"
          hide-details
          class="filter-bar__limit"
          @update:model-value="reload(true)"
        />
        <v-switch
          v-model="filters.hideUnavailable"
          :label="t('gallery.hideUnavailable', '隐藏已清理')"
          color="primary"
          density="compact"
          hide-details
          inset
          class="gallery-switch"
          @update:model-value="reload(true)"
        />
      </div>

      <div v-if="!items.length" class="gallery-empty">
        <span class="gallery-empty__icon">
          <v-icon icon="$images" size="24" />
        </span>
        <div class="gallery-empty__text">
          {{ t("gallery.empty", "暂无生成图片") }}
        </div>
      </div>

      <div v-else class="gallery-grid">
        <article
          v-for="item in items"
          :key="item.id"
          class="gallery-card"
        >
          <div
            v-lazy-preview="item"
            class="thumb gallery-thumb"
            :class="{ 'thumb--empty': !item.available }"
            @click="handleThumbClick(item)"
          >
            <img
              v-if="previewSrc(item.task_id, item.image_index)"
              :src="previewSrc(item.task_id, item.image_index)"
              alt=""
              loading="lazy"
              decoding="async"
              class="gallery-thumb__img"
            />
            <span v-else-if="!item.available" class="gallery-thumb__empty">
              {{ t("gallery.unavailable", "文件已清理") }}
            </span>
            <span
              v-else-if="previewError(item.task_id, item.image_index)"
              class="gallery-thumb__empty"
            >
              {{ t("detail.previewFailed", "预览失败") }}
            </span>
            <div v-else class="gallery-thumb__skeleton" aria-hidden="true" />
          </div>

          <div class="gallery-body">
            <div class="gallery-meta">
              <span class="gallery-model" :title="item.model || '--'">
                {{ item.model || "--" }}
              </span>
              <span class="gallery-index">#{{ item.image_index }}</span>
            </div>
            <div class="gallery-prompt prompt-clamp">
              {{ item.prompt_summary || item.task_id }}
            </div>
            <div class="gallery-time">{{ formatDateTime(item.generated_at) }}</div>
          </div>

          <div class="gallery-actions">
            <v-btn
              size="small"
              variant="text"
              prepend-icon="$list"
              @click="emit('openTask', item.task_id)"
            >
              {{ t("gallery.openTask", "查看任务") }}
            </v-btn>
            <v-spacer />
            <v-btn
              icon="$download"
              size="small"
              variant="text"
              :disabled="!item.available"
              @click="downloadItem(item)"
            />
          </div>
        </article>
      </div>

      <div class="pager-bar">
        <v-btn
          variant="text"
          size="small"
          :disabled="offset <= 0"
          @click="reload(false, -1)"
        >
          {{ t("gallery.prevPage", "上一页") }}
        </v-btn>
        <span class="pager-info">
          {{ t("gallery.pageInfo", "第 {page} / {pages} 页", pageText) }}
        </span>
        <v-btn
          variant="text"
          size="small"
          :disabled="offset + filters.limit >= total"
          @click="reload(false, 1)"
        >
          {{ t("gallery.nextPage", "下一页") }}
        </v-btn>
      </div>
    </section>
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
import {
  computed,
  inject,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from "vue";
import { apiGet, downloadFile } from "../api";
import { t } from "../i18n";
import { formatDateTime } from "../utils";
import { previewKey, usePreview } from "../usePreview";
import ImageLightbox from "../components/ImageLightbox.vue";

const props = defineProps({
  refreshKey: { type: Number, default: 0 },
});

const emit = defineEmits(["openTask"]);
const notify = inject("notify", () => {});
const { cache, loadPreview, cancelPendingPreview } = usePreview();

const observedThumbs = new WeakMap();
let lazyObserver = null;

function ensureLazyObserver() {
  if (lazyObserver || typeof window === "undefined" || !("IntersectionObserver" in window)) {
    return lazyObserver;
  }
  lazyObserver = new window.IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) {
          continue;
        }
        const target = observedThumbs.get(entry.target);
        lazyObserver.unobserve(entry.target);
        observedThumbs.delete(entry.target);
        if (target) {
          loadPreview(target.taskId, target.index);
        }
      }
    },
    { rootMargin: "220px 0px", threshold: 0.01 },
  );
  return lazyObserver;
}

function observeThumb(el, item) {
  const prev = observedThumbs.get(el);
  if (prev) {
    if (item && prev.taskId === item.task_id && prev.index === item.image_index) {
      return;
    }
    lazyObserver?.unobserve(el);
    observedThumbs.delete(el);
    cancelPendingPreview(prev.taskId, prev.index);
  }
  if (!item?.available) {
    return;
  }
  const key = previewKey(item.task_id, item.image_index);
  if (cache[key]?.data_url || cache[key]?.error || cache[key]?.loading) {
    return;
  }
  const observer = ensureLazyObserver();
  if (!observer) {
    loadPreview(item.task_id, item.image_index);
    return;
  }
  observedThumbs.set(el, { taskId: item.task_id, index: item.image_index });
  observer.observe(el);
}

const vLazyPreview = {
  mounted(el, binding) {
    observeThumb(el, binding.value);
  },
  updated(el, binding) {
    observeThumb(el, binding.value);
  },
  unmounted(el) {
    const prev = observedThumbs.get(el);
    lazyObserver?.unobserve(el);
    observedThumbs.delete(el);
    if (prev) {
      cancelPendingPreview(prev.taskId, prev.index);
    }
  },
};

const filters = reactive({
  keyword: "",
  model: "",
  days: 7,
  limit: 48,
  hideUnavailable: true,
});

const items = ref([]);
const total = ref(0);
const offset = ref(0);
const availableCount = ref(0);
const hiddenCount = ref(0);
const loading = ref(false);
const availableModels = ref([]);
const lightbox = reactive({
  open: false,
  src: "",
  title: "",
  downloadEndpoint: "",
  filename: "",
});

let searchTimer = null;
let pendingReload = null;

const modelOptions = computed(() => [
  { title: t("gallery.modelAll", "全部模型"), value: "" },
  ...availableModels.value.map((model) => ({ title: model, value: model })),
]);

const dayOptions = computed(() => [
  { title: t("gallery.daysAll", "全部时间"), value: 0 },
  { title: t("gallery.days1", "近 1 天"), value: 1 },
  { title: t("gallery.days7", "近 7 天"), value: 7 },
  { title: t("gallery.days30", "近 30 天"), value: 30 },
]);

const countText = computed(() => ({
  total: total.value,
  available: availableCount.value,
}));

const pageText = computed(() => ({
  page: Math.floor(offset.value / Math.max(1, filters.limit)) + 1,
  pages: Math.max(1, Math.ceil(total.value / Math.max(1, filters.limit))),
}));

const previewSrc = (taskId, index) =>
  cache[previewKey(taskId, index)]?.data_url || "";

const previewError = (taskId, index) =>
  Boolean(cache[previewKey(taskId, index)]?.error);

function selectDays(nextDays) {
  if (filters.days === nextDays) {
    return;
  }
  filters.days = nextDays;
  reload(true);
}

function debouncedReload() {
  if (searchTimer) {
    window.clearTimeout(searchTimer);
  }
  searchTimer = window.setTimeout(() => reload(true), 300);
}

async function reload(resetOffset = false, pageDelta = 0) {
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
    const result = await apiGet("page/gallery", {
      model: filters.model,
      days: filters.days,
      limit: filters.limit,
      offset: offset.value,
      available_only: filters.hideUnavailable ? 1 : 0,
      keyword: filters.keyword.trim(),
    });
    items.value = result?.items || [];
    total.value = result?.total || 0;
    availableCount.value = result?.available_count || 0;
    hiddenCount.value = result?.hidden_count || 0;
    availableModels.value = result?.models || [];
    if (pageDelta) {
      window.scrollTo({ top: 0, behavior: "auto" });
    }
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

function handleThumbClick(item) {
  if (!item?.available) {
    return;
  }
  if (previewError(item.task_id, item.image_index)) {
    loadPreview(item.task_id, item.image_index, {
      priority: true,
      force: true,
    });
    return;
  }
  openImage(item);
}

async function openImage(item) {
  lightbox.title = `${item.task_id} #${item.image_index}`;
  lightbox.downloadEndpoint = item.download_endpoint;
  lightbox.filename = item.filename || "image.png";
  lightbox.src = previewSrc(item.task_id, item.image_index);
  lightbox.open = true;
  const preview = await loadPreview(item.task_id, item.image_index, {
    priority: true,
  });
  if (preview?.data_url) {
    lightbox.src = preview.data_url;
  }
}

function downloadItem(item) {
  downloadFile(item.download_endpoint, item.filename || "image.png");
}

function downloadLightbox() {
  if (lightbox.downloadEndpoint) {
    downloadFile(lightbox.downloadEndpoint, lightbox.filename);
  }
}

watch(
  () => props.refreshKey,
  () => reload(true),
);

onMounted(() => reload(true));

onBeforeUnmount(() => {
  if (searchTimer) {
    window.clearTimeout(searchTimer);
  }
  if (lazyObserver) {
    lazyObserver.disconnect();
    lazyObserver = null;
  }
});
</script>

<style scoped>
.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding-bottom: 16px;
  margin-bottom: 18px;
  border-bottom: 1px solid var(--stats-border);
}

.filter-bar__keyword {
  min-width: 200px;
  flex: 1 1 260px;
}

.filter-bar__model {
  flex: 0 1 190px;
  min-width: 150px;
}

.filter-bar__limit {
  flex: 0 0 104px;
}

.gallery-switch {
  flex: none;
  margin-left: 4px;
}

.gallery-switch :deep(.v-label) {
  font-size: 13px;
  color: var(--stats-muted);
  opacity: 1;
}

.gallery-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 16px;
}

.gallery-card {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border-radius: 14px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.gallery-card:hover {
  border-color: var(--stats-border-strong);
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.05);
}

.gallery-thumb {
  border-radius: 0;
  aspect-ratio: 1;
}

.gallery-thumb__img {
  animation: gallery-fade-in 0.2s ease;
  transition: transform 0.25s ease;
}

.gallery-card:hover .gallery-thumb__img {
  transform: scale(1.02);
}

.gallery-thumb__skeleton {
  width: 100%;
  height: 100%;
  background: linear-gradient(
    90deg,
    rgba(var(--v-theme-on-surface), 0.04) 25%,
    rgba(var(--v-theme-on-surface), 0.09) 50%,
    rgba(var(--v-theme-on-surface), 0.04) 75%
  );
  background-size: 200% 100%;
  animation: gallery-shimmer 1.4s ease-in-out infinite;
}

@keyframes gallery-shimmer {
  0% {
    background-position: 200% 0;
  }
  100% {
    background-position: -200% 0;
  }
}

@keyframes gallery-fade-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

.gallery-thumb__empty {
  padding: 8px;
  text-align: center;
  font-size: 12.5px;
  color: var(--stats-subtle);
}

.gallery-body {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 12px 14px 10px;
}

.gallery-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.gallery-model {
  font-size: 12px;
  font-weight: 500;
  color: var(--stats-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.gallery-index,
.gallery-time {
  font-size: 12px;
  color: var(--stats-subtle);
  font-variant-numeric: tabular-nums;
}

.gallery-prompt {
  font-size: 13px;
  line-height: 1.5;
  color: var(--stats-text);
}

.gallery-actions {
  display: flex;
  align-items: center;
  padding: 6px 6px 6px 8px;
  margin-top: auto;
  border-top: 1px solid var(--stats-border);
}

.gallery-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 68px 16px;
}

.gallery-empty__icon {
  display: grid;
  place-items: center;
  width: 48px;
  height: 48px;
  border-radius: 14px;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.gallery-empty__text {
  font-size: 14px;
  color: var(--stats-muted);
}

.pager-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--stats-border);
}

.pager-info {
  font-size: 12px;
  color: var(--stats-subtle);
  font-variant-numeric: tabular-nums;
}
</style>
