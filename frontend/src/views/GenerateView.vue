<template>
  <div class="generate-grid">
    <section class="stat-card panel-card generate-form-panel">
      <div class="card-head">
        <div>
          <h2 class="section-title">{{ t("form.title", "创建生图任务") }}</h2>
        </div>
        <v-btn
          color="primary"
          variant="flat"
          rounded="lg"
          prepend-icon="$send"
          :loading="submitting"
          :disabled="!canSubmit"
          @click="submit"
        >
          {{
            submitting ? t("submitting", "提交中...") : t("submit", "开始生成")
          }}
        </v-btn>
      </div>

      <div class="form-stack">
        <ConfigField :label="t('form.prompt', '提示词')">
          <FormField
            kind="textarea"
            v-model="form.prompt"
            :placeholder="
              t(
                'form.promptPlaceholder',
                '描述你想生成的画面，也可以只选择预设或人设。',
              )
            "
            rows="6"
            auto-grow
            variant="outlined"
            hide-details
          />
        </ConfigField>

        <NegativePromptField
          v-model="overrides.negative_prompt"
          :disabled="negativeUnavailable"
        />
        <div class="params-grid" :class="{ 'with-pixels': options.native }">
          <ConfigField
            label=""
            :description="modelHint"
            class="params-grid__model"
          >
            <ModelSelector
              v-model="form.model"
              :options="modelOptions"
              :placeholder="'跟随模板或默认模型 · ' + inheritedModel"
              label="生成模型"
            />
          </ConfigField>

          <ConfigField :label="t('form.imageCount', '生成数量')">
            <FormField
              kind="text-field"
              v-model.number="form.imageCount"
              type="number"
              :min="1"
              :max="maxImageCount"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            :label="t('form.aspectRatio', '宽高比')"
            :disabled="!supportsAspectRatio || !!form.pixels"
          >
            <FormField
              kind="select"
              v-model="form.aspectRatio"
              :items="aspectRatioOptions"
              :disabled="!supportsAspectRatio || !!form.pixels"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            :label="t('form.resolution', '分辨率')"
            :disabled="!supportsResolution || !!form.pixels"
          >
            <FormField
              kind="select"
              v-model="form.resolution"
              :items="resolutionOptions"
              :disabled="!supportsResolution || !!form.pixels"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>
          <ConfigField
            v-if="options.native"
            label="原生尺寸"
            :description="pixelHint"
          >
            <FormField
              kind="text-field"
              v-model="form.pixels"
              placeholder="1024x1024"
              aria-label="原生尺寸"
              variant="outlined"
              density="comfortable"
              hide-details
              clearable
            />
          </ConfigField>
        </div>
        <details v-if="Object.keys(options.parameters).length">
          <summary>高级参数</summary>
          <ParameterFields v-model="overrides" :specs="options.parameters" />
        </details>
        <v-alert v-if="invalidParameters" type="warning" variant="tonal">{{
          invalidParameters
        }}</v-alert>
        <div class="tags-grid">
          <div>
            <div class="field-label">
              <span>{{ t("form.presets", "预设") }}</span>
              <span class="field-hint">{{ t("form.optional", "可选") }}</span>
            </div>
            <div v-if="!presets.length" class="field-empty">
              {{ t("form.noPresets", "暂无预设") }}
            </div>
            <div v-else class="tag-pills">
              <button
                v-for="preset in presets"
                :key="preset.name"
                type="button"
                class="tag-pill"
                :class="{
                  'tag-pill--active': selectedPresets.includes(preset.name),
                }"
                :title="preset.summary"
                @click="toggleSelection(selectedPresets, preset.name)"
              >
                <span>{{ preset.name }}</span>
              </button>
            </div>
          </div>

          <div>
            <div class="field-label">
              <span>{{ t("form.personas", "人设") }}</span>
              <span class="field-hint">{{ t("form.optional", "可选") }}</span>
            </div>
            <div v-if="!personas.length" class="field-empty">
              {{ t("form.noPersonas", "暂无人设") }}
            </div>
            <div v-else class="tag-pills">
              <button
                v-for="persona in personas"
                :key="persona.name"
                type="button"
                class="tag-pill"
                :class="{
                  'tag-pill--active': selectedPersonas.includes(persona.name),
                }"
                :title="persona.summary"
                @click="toggleSelection(selectedPersonas, persona.name)"
              >
                <v-icon v-if="persona.has_image" icon="$image" size="14" />
                <span>{{ persona.name }}</span>
              </button>
            </div>
          </div>
        </div>

        <div class="reference-section">
          <div class="reference-controls">
            <span class="field-label"
              >参考图<span v-if="options.max_refs" class="field-hint"
                >最多 {{ options.max_refs }} 张（含模板）</span
              ></span
            >
            <v-checkbox
              v-if="options.edit && supportsImageToImage"
              v-model="form.strictEdit"
              density="compact"
              color="primary"
              hide-details
              label="严格编辑底图"
            />
            <v-checkbox
              v-if="options.gif"
              v-model="form.gif"
              density="compact"
              color="primary"
              hide-details
              label="生成 GIF 动图"
            />
          </div>
          <v-file-input
            v-model="pendingFiles"
            label="上传参考图"
            :hint="referenceHint"
            :disabled="!supportsImageToImage || uploading"
            :loading="uploading"
            accept="image/*"
            multiple
            chips
            show-size
            variant="outlined"
            density="comfortable"
            persistent-hint
            prepend-icon=""
            prepend-inner-icon="$image"
            @update:model-value="handleFiles"
          />

          <div v-if="uploads.length" class="reference-grid">
            <div
              v-for="upload in uploads"
              :key="upload.token"
              class="reference-item"
            >
              <div
                class="thumb reference-thumb"
                :title="t('form.openReference', '点击查看大图')"
                @click="openReference(upload)"
              >
                <img
                  v-if="upload.preview_url"
                  :src="upload.preview_url"
                  :alt="upload.filename"
                />
                <v-icon v-else icon="$image" size="18" />
                <v-btn
                  class="reference-remove"
                  icon="$close"
                  size="x-small"
                  color="surface"
                  variant="flat"
                  :title="t('form.removeReference', '移除参考图')"
                  @click.stop="removeUpload(upload.token)"
                />
              </div>
              <div class="reference-name" :title="upload.filename">
                {{ upload.filename }}
              </div>
              <div class="field-hint">{{ formatBytes(upload.size) }}</div>
            </div>
          </div>

          <div v-if="uploads.length" class="reference-count">
            {{
              t("form.referenceCount", "已选择 {count} 张参考图", {
                count: uploads.length,
              })
            }}
          </div>
        </div>
      </div>
    </section>

    <div class="generate-queue-slot">
      <section class="stat-card panel-card generate-queue-panel">
        <div class="card-head compact">
          <div class="queue-title-wrap">
            <div class="section-title">
              {{ t("form.resultTitle", "本次生成") }}
            </div>
            <span v-if="results.length" class="queue-count-pill">
              {{ results.length }}
            </span>
          </div>
          <v-btn
            v-if="results.length"
            variant="text"
            size="small"
            @click="clearResults"
          >
            {{ t("form.clearResult", "关闭结果") }}
          </v-btn>
        </div>

        <div v-if="!results.length" class="result-empty">
          <span class="result-empty__icon">
            <v-icon icon="$images" size="24" />
          </span>
          <div class="result-empty__title">
            {{ t("form.resultEmptyTitle", "提交后在此查看结果") }}
          </div>
          <div class="result-empty__desc">
            {{
              t(
                "form.resultEmptyDescription",
                "生成进度、错误信息和图片结果会显示在这里，无需离开当前页面。",
              )
            }}
          </div>
        </div>

        <div v-else class="result-list stats-scroll">
          <div v-for="task in results" :key="task.task_id" class="result-task">
            <div class="result-task__head">
              <div class="result-task__meta">
                <span
                  class="status-badge"
                  :style="{ color: statusCssColor(task.status) }"
                >
                  <span
                    class="status-dot"
                    :style="{ background: statusCssColor(task.status) }"
                  />
                  {{ statusLabel(task.status) }}
                </span>
                <span class="result-task__model">{{ task.model || "--" }}</span>
              </div>
              <div class="result-task__actions">
                <v-btn
                  v-if="task.active"
                  icon="$stop"
                  size="x-small"
                  variant="text"
                  color="error"
                  @click="cancelTask(task.task_id)"
                />
                <v-btn
                  icon="$openInNew"
                  size="x-small"
                  variant="text"
                  :title="t('form.openTask', '在任务页查看')"
                  @click="emit('openTask', task.task_id)"
                />
              </div>
            </div>

            <div class="prompt-clamp result-task__prompt">
              {{ task.prompt_summary || task.prompt || "--" }}
            </div>

            <v-progress-linear
              v-if="task.active"
              :model-value="task.progress_percent || 0"
              color="primary"
              height="5"
              rounded
              class="mb-2"
            />
            <div class="mono result-task__stats">
              {{ task.current_index || 0 }} / {{ task.requested_count || 1 }} ·
              {{ formatDuration(task.duration_seconds) }}
            </div>

            <v-alert
              v-if="task.error"
              type="error"
              variant="tonal"
              density="compact"
              rounded="lg"
              class="mb-3"
              :text="task.error"
            />

            <div v-if="task.result_images?.length" class="result-grid">
              <div
                v-for="image in task.result_images"
                :key="image.index"
                class="thumb result-thumb"
                @click="openImage(task, image)"
              >
                <img
                  v-if="previewSrc(task.task_id, image.index)"
                  :src="previewSrc(task.task_id, image.index)"
                  alt=""
                />
                <v-progress-circular v-else indeterminate size="16" />
              </div>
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
import ModelSelector from "../components/common/ModelSelector.vue";
import {
  computed,
  inject,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from "vue";
import { apiGet, apiPost, downloadFile, uploadFile } from "../api";
import {
  requestOptions,
  parameterError,
} from "../composables/requestOptions.mjs";
import NegativePromptField from "../components/common/NegativePromptField.vue";
import ParameterFields from "../components/schema/ParameterFields.vue";
import ConfigField from "../components/config/ConfigField.vue";
import { t } from "../i18n";
import {
  ASPECT_RATIOS,
  RESOLUTIONS,
  formatBytes,
  formatDuration,
  statusCssColor,
  statusLabel,
} from "../utils";
import { previewKey, usePreview } from "../usePreview";
import ImageLightbox from "../components/ImageLightbox.vue";

const props = defineProps({
  initialTemplate: Object,
  pluginState: { type: Object, default: null },
  refreshKey: { type: Number, default: 0 },
});

const emit = defineEmits(["openTask"]);
const notify = inject("notify", () => {});
const { cache, loadPreview } = usePreview();

const form = reactive({
  prompt: "",
  pixels: "",
  strictEdit: false,
  gif: false,
  model: "",
  imageCount: 1,
  aspectRatio: "",
  resolution: "",
});

const selectedPresets = ref(
  props.initialTemplate?.kind === "preset" ? [props.initialTemplate.name] : [],
);
const selectedPersonas = ref(
  props.initialTemplate?.kind === "persona" ? [props.initialTemplate.name] : [],
);
const pendingFiles = ref([]);
const uploads = ref([]);
const uploading = ref(false);
const submitting = ref(false);
const results = ref([]);
const lightbox = reactive({
  open: false,
  src: "",
  title: "",
  downloadEndpoint: "",
  filename: "",
});

let pollTimer = null;
let formInitialized = false;

const presets = computed(() => props.pluginState?.presets || []);
const personas = computed(() => props.pluginState?.personas || []);
const maxImageCount = computed(() => props.pluginState?.max_image_count || 10);

// Capability flags follow the model picked in the form; the active model only
// acts as the fallback while the model list is unavailable.
const inheritedModel = computed(() => {
  for (const [names, items] of [
    [selectedPresets.value, presets.value],
    [selectedPersonas.value, personas.value],
  ]) {
    for (const name of names) {
      const bound = items.find((item) => item.name === name)?.model;
      if (bound) return bound;
    }
  }
  return props.pluginState?.current_model || "";
});

const inheritedModelLabel = computed(() => {
  const key = inheritedModel.value;
  if (!key) return "未配置";
  const state = props.pluginState || {};
  return state.routes?.[key]?.display_name || state.model_names?.[key] || key;
});

const supportsAspectRatio = computed(
  () => options.value.supports_ratio !== false,
);
const supportsResolution = computed(
  () => options.value.supports_resolution !== false,
);
const supportsImageToImage = computed(
  () => options.value.supports_image_to_image !== false,
);

const overrides = ref({});
const options = computed(() =>
  requestOptions(props.pluginState || {}, form.model || inheritedModel.value),
);
const invalidParameters = computed(() =>
  parameterError(props.pluginState, options.value, overrides.value),
);
const negativeUnavailable = computed(
  () =>
    !!(form.model || inheritedModel.value) &&
    !options.value.negative_prompt &&
    Object.keys(props.pluginState?.request_options || {}).length > 0,
);
const pixelHint = computed(() => {
  const limits = options.value.limits;
  return (
    "填写宽x高后优先使用像素尺寸，清空后恢复宽高比和分辨率。" +
    (limits
      ? `宽高步进 ${limits.step_x} × ${limits.step_y}，最多 ${limits.max_pixels} 像素。`
      : "")
  );
});
watch(
  () => form.model || inheritedModel.value,
  () => {
    const removed = [];
    for (const key of Object.keys(overrides.value)) {
      if (key === "negative_prompt") {
        if (!negativeUnavailable.value || overrides.value[key] == null)
          continue;
      } else if (Object.hasOwn(options.value.parameters, key)) continue;
      removed.push(key);
      delete overrides.value[key];
    }
    if (form.strictEdit && !options.value.edit) {
      form.strictEdit = false;
      removed.push("严格编辑");
    }
    if (form.gif && !options.value.gif) {
      form.gif = false;
      removed.push("GIF");
    }
    if (form.pixels && !options.value.native) {
      form.pixels = "";
      removed.push("原生尺寸");
    }
    if (removed.length)
      notify("当前模型不支持，已取消覆盖：" + removed.join("、"));
  },
  { flush: "sync" },
);
const modelOptions = computed(() => {
  const state = props.pluginState || {};
  const channels =
    state.model_channels ||
    Object.fromEntries((state.available_models || []).map((key) => [key, ""]));
  const groups = new Map();
  for (const [channel, id] of Object.entries(channels)) {
    if (id && !groups.has(id.toLowerCase())) {
      groups.set(id.toLowerCase(), { id, sample: channel });
    }
  }
  const routes = Object.entries(state.routes || {}).map(([value, r]) => ({
    value,
    title: r.display_name || value.slice(7),
    subtitle: "自动路由 · " + value.slice(7),
    group: "route",
    route: true,
  }));
  const logical = [...groups.values()].map(({ id, sample }) => ({
    title: state.model_names?.[sample] || id,
    value: id,
    subtitle: "按优先级选择供应商",
    group: "logical",
  }));
  const exact = Object.keys(channels).map((key) => ({
    title: state.model_names?.[key]
      ? key.split("/")[0] + " / " + state.model_names[key]
      : key,
    value: key,
    subtitle: "指定供应商",
    group: "exact",
  }));
  return [
    {
      title: "跟随模板或默认模型 · " + inheritedModelLabel.value,
      value: "",
    },
    ...routes,
    ...logical,
    ...exact,
  ];
});
const modelHint = computed(() =>
  modelOptions.value.length ? "" : t("form.noModels", "使用当前配置模型"),
);

const automaticSize = computed(() => ({
  title: t("form.automaticSize", "自动（预设优先）"),
  value: "",
}));

const aspectRatioOptions = computed(() => [
  automaticSize.value,
  ...ASPECT_RATIOS.map((value) => ({
    title: value === "不指定" ? t("form.unspecified", "不指定") : value,
    value,
  })),
]);

const resolutionOptions = computed(() => [
  automaticSize.value,
  ...RESOLUTIONS.map((value) => ({
    title: value === "不指定" ? t("form.unspecified", "不指定") : value,
    value,
  })),
]);

const referenceHint = computed(() =>
  supportsImageToImage.value
    ? t(
        "form.referenceHint",
        "支持 jpg/png/webp/gif/heic/heif，按配置限制大小。",
      )
    : t("form.referenceUnsupported", "当前适配器未声明图生图能力。"),
);

const canSubmit = computed(
  () =>
    !invalidParameters.value &&
    !submitting.value &&
    !uploading.value &&
    (form.prompt.trim().length > 0 ||
      selectedPresets.value.length > 0 ||
      selectedPersonas.value.length > 0),
);

const previewSrc = (taskId, index) =>
  cache[previewKey(taskId, index)]?.data_url || "";

function toggleSelection(list, name) {
  const idx = list.indexOf(name);
  if (idx >= 0) {
    list.splice(idx, 1);
  } else {
    list.push(name);
  }
}

async function handleFiles(files) {
  const list = Array.isArray(files) ? files : files ? [files] : [];
  if (!list.length) {
    return;
  }
  uploading.value = true;
  try {
    for (const file of list) {
      const upload = await uploadFile("page/reference/upload", file);
      // Keep a local object URL so the uploaded image can be previewed before
      // the task is submitted; released again when the entry goes away.
      uploads.value.push({ ...upload, preview_url: URL.createObjectURL(file) });
    }
    notify(t("message.uploaded", "参考图已上传"));
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    uploading.value = false;
    pendingFiles.value = [];
  }
}

function releaseUploadPreviews(items) {
  for (const item of items) {
    if (item?.preview_url) {
      URL.revokeObjectURL(item.preview_url);
    }
  }
}

function removeUpload(token) {
  releaseUploadPreviews(uploads.value.filter((item) => item.token === token));
  uploads.value = uploads.value.filter((item) => item.token !== token);
}

async function submit() {
  if (!canSubmit.value) {
    return;
  }
  submitting.value = true;
  try {
    const { negative_prompt, ...parameters } = overrides.value;
    const result = await apiPost("page/generate", {
      negative_prompt: negativeUnavailable.value ? undefined : negative_prompt,
      parameters,
      pixels: form.pixels?.trim() || "",
      strict_edit: form.strictEdit,
      prompt: form.prompt.trim(),
      gif: form.gif,
      model: form.model || "",
      image_count: form.imageCount || 1,
      aspect_ratio: form.pixels ? undefined : form.aspectRatio || undefined,
      resolution: form.pixels ? undefined : form.resolution || undefined,
      presets: selectedPresets.value,
      personas: selectedPersonas.value,
      reference_tokens: uploads.value.map((item) => item.token),
    });
    const task =
      result.task ||
      (result.task_id ? { task_id: result.task_id, active: true } : null);
    if (task) {
      results.value = [
        task,
        ...results.value.filter((item) => item.task_id !== task.task_id),
      ];
      loadTaskPreviews(task);
      startPolling();
    }
    notify(t("message.taskSubmitted", "任务已提交"));
    form.prompt = "";
    form.gif = false;
    overrides.value = {};
    form.pixels = "";
    form.strictEdit = false;
    releaseUploadPreviews(uploads.value);
    uploads.value = [];
    selectedPresets.value = [];
    selectedPersonas.value = [];
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  } finally {
    submitting.value = false;
  }
}

function loadTaskPreviews(task) {
  for (const image of task?.result_images || []) {
    loadPreview(task.task_id, image.index);
  }
}

async function refreshResults() {
  const active = results.value.filter((task) => task.active);
  if (!active.length) {
    stopPolling();
    return;
  }
  await Promise.all(
    active.map(async (task) => {
      try {
        const result = await apiGet(
          `page/tasks/${encodeURIComponent(task.task_id)}`,
        );
        const index = results.value.findIndex(
          (item) => item.task_id === task.task_id,
        );
        if (index >= 0 && result?.task) {
          results.value[index] = result.task;
          loadTaskPreviews(result.task);
        }
      } catch {
        // Keep the previous snapshot on transient failures.
      }
    }),
  );
  if (!results.value.some((task) => task.active)) {
    stopPolling();
  }
}

function startPolling() {
  if (pollTimer) {
    return;
  }
  pollTimer = window.setInterval(refreshResults, 3000);
}

function stopPolling() {
  if (pollTimer) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
}

async function cancelTask(taskId) {
  try {
    await apiPost(`page/tasks/${encodeURIComponent(taskId)}/cancel`, {});
    notify(t("message.cancelled", "已请求取消任务"));
    await refreshResults();
  } catch (error) {
    notify(error?.message || t("error.generic", "操作失败"), "error");
  }
}

function clearResults() {
  results.value = [];
  stopPolling();
}

async function openImage(task, image) {
  lightbox.title = `${task.task_id} #${image.index}`;
  lightbox.downloadEndpoint = image.download_endpoint;
  lightbox.filename = image.filename || "image.png";
  lightbox.src = previewSrc(task.task_id, image.index);
  lightbox.open = true;
  const preview = await loadPreview(task.task_id, image.index, {
    priority: true,
  });
  if (preview?.data_url) {
    lightbox.src = preview.data_url;
  }
}

function openReference(upload) {
  lightbox.title = upload.filename || t("form.referenceImages", "参考图");
  lightbox.downloadEndpoint = "";
  lightbox.filename = "";
  lightbox.src = upload.preview_url || "";
  lightbox.open = true;
}

function downloadLightbox() {
  if (lightbox.downloadEndpoint) {
    downloadFile(lightbox.downloadEndpoint, lightbox.filename);
  }
}

watch(
  () => props.refreshKey,
  async () => {
    if (results.value.some((task) => task.active)) {
      await refreshResults();
    }
  },
);

watch(
  () => props.pluginState,
  (state) => {
    if (!state || formInitialized) {
      return;
    }
    formInitialized = true;
    const history = props.initialTemplate?.task;
    if (history) {
      form.model = history.model;
      form.prompt = history.prompt;
      form.gif = !!history.gif;
      form.strictEdit = !!history.strict_edit;
      form.pixels = history.pixels || "";
      form.aspectRatio = history.aspect_ratio || "";
      form.resolution = history.resolution || "";
      form.imageCount = history.requested_count || 1;
      overrides.value = {
        ...history.parameters,
        ...(history.negative_prompt != null
          ? { negative_prompt: history.negative_prompt }
          : {}),
      };
      if (history.reference_image_count) notify("请重新添加参考图后提交");
      return;
    }
    form.model = "";
    form.imageCount = Math.min(
      Math.max(1, state.default_image_count || 1),
      state.max_image_count || 8,
    );
  },
  { immediate: true },
);

onMounted(() => {
  if (results.value.some((task) => task.active)) {
    startPolling();
  }
});

onBeforeUnmount(() => {
  stopPolling();
  releaseUploadPreviews(uploads.value);
});
</script>

<style scoped>
.generate-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.38fr) minmax(0, 0.92fr);
  gap: 20px;
  align-items: stretch;
}

.generate-form-panel {
  min-width: 0;
}

.generate-queue-slot {
  position: relative;
  min-width: 0;
  min-height: 0;
}

.generate-queue-panel {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.queue-title-wrap {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.queue-count-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  height: 22px;
  padding: 0 7px;
  border-radius: 999px;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.result-list {
  flex: 1 1 0;
  min-height: 0;
  overflow-y: auto;
  padding-right: 6px;
}

.form-stack {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.params-grid {
  display: grid;
  grid-template-columns: minmax(0, 2fr) repeat(3, minmax(0, 1fr));
  gap: 12px;
  align-items: end;
}

.params-grid.with-pixels {
  grid-template-columns: minmax(0, 1.9fr) repeat(3, minmax(0, 1fr)) minmax(
      118px,
      1.1fr
    );
}
.reference-controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin-bottom: 10px;
}
.reference-controls .field-label {
  margin: 0 auto 0 0;
}
.reference-controls .v-checkbox {
  flex: 0 0 auto;
}
summary {
  cursor: pointer;
  font-weight: 600;
}
.tags-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--stats-border);
}

.field-label {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--stats-text);
}

.field-hint {
  font-size: 12px;
  font-weight: 400;
  color: var(--stats-subtle);
}

.field-empty {
  font-size: 13px;
  color: var(--stats-subtle);
}

.tag-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tag-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 12px;
  border-radius: var(--astrbot-radius-pill);
  border: 1px solid var(--stats-border);
  background: transparent;
  color: var(--stats-muted);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease;
}

.tag-pill:hover {
  border-color: var(--stats-border-strong);
  color: var(--stats-text);
}

.tag-pill--active {
  background: var(--stats-soft);
  border-color: rgba(var(--v-theme-primary), 0.35);
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}

.reference-section {
  padding-top: 16px;
  border-top: 1px solid var(--stats-border);
}

.reference-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(88px, 1fr));
  gap: 12px;
  margin-top: 12px;
}

.reference-item {
  min-width: 0;
}

.reference-thumb {
  border: 1px solid var(--stats-border);
}

.reference-remove {
  position: absolute;
  top: 4px;
  right: 4px;
  opacity: 0.9;
}

.reference-name {
  margin-top: 6px;
  font-size: 12px;
  color: var(--stats-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.reference-count {
  margin-top: 10px;
  font-size: 12px;
  color: var(--stats-subtle);
}

.result-empty {
  flex: 1 1 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 24px 16px;
}

.result-empty__icon {
  display: grid;
  place-items: center;
  width: 48px;
  height: 48px;
  border-radius: 14px;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
  margin-bottom: 4px;
}

.result-empty__title {
  font-size: 15px;
  font-weight: 600;
  color: var(--stats-text);
}

.result-empty__desc {
  max-width: 300px;
  text-align: center;
  font-size: 13px;
  line-height: 1.55;
  color: var(--stats-muted);
}

.result-task + .result-task {
  margin-top: 20px;
  padding-top: 20px;
  border-top: 1px solid var(--stats-border);
}

.result-task__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.result-task__meta {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: var(--astrbot-radius-pill);
  background: rgba(var(--v-theme-on-surface), 0.05);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  flex: none;
}

.result-task__model {
  font-size: 12.5px;
  color: var(--stats-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.result-task__actions {
  display: flex;
  align-items: center;
  gap: 2px;
  flex: none;
}

.result-task__prompt {
  font-size: 13px;
  line-height: 1.55;
  color: var(--stats-text);
  margin-bottom: 8px;
}

.result-task__stats {
  color: var(--stats-subtle);
  margin-bottom: 10px;
}

.result-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.result-thumb {
  aspect-ratio: 1;
}

@media (max-width: 1080px) {
  .generate-grid {
    grid-template-columns: 1fr;
  }

  .generate-queue-slot {
    position: static;
  }

  .generate-queue-panel {
    position: static;
    inset: auto;
    height: auto;
    max-height: 540px;
  }

  .result-empty {
    padding: 48px 16px;
  }
}

@media (max-width: 720px) {
  .params-grid,
  .params-grid.with-pixels {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .params-grid__model {
    grid-column: 1 / -1;
  }
  .params-grid.with-pixels > :last-child {
    grid-column: 2;
    grid-row: 2;
  }

  .tags-grid {
    grid-template-columns: 1fr;
  }
}
</style>
