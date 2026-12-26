<template>
  <div class="cfg-stack">
    <v-progress-linear v-if="busy" indeterminate color="primary" />
    <v-expansion-panels flat variant="accordion">
      <v-expansion-panel class="stat-card" title="模板库设置 · 快捷指令与正文匹配">
        <v-expansion-panel-text>
    <section class="mb-4">
      <v-switch :model-value="shortcutsEnabled" color="primary" hide-details
        label="启用预设与人设快捷指令"
        @update:model-value="value => persist({ ...props.modelValue, shortcuts_enabled: value })" />
      <p class="section-subtitle">
        {{ legacyMixed ? "当前仅部分模板沿用旧设置。切换后统一控制所有模板。" : "开启后可直接发送 /模板名 或自定义指令。关闭保留别名，不影响模型快捷指令。" }}
      </p>
    </section>
    <!-- Prompt Body Matching Card -->
    <section class="mb-4">
      <div class="card-head compact mb-0">
        <div>
          <div class="eyebrow-label">Matching</div>
          <h2 class="section-title">
            {{ t("config.templates.matchTitle", "提示词正文匹配") }}
          </h2>
          <p class="section-subtitle">
            {{
              t(
                "config.templates.matchHint",
                "默认仅在提示词开头连续匹配预设/人设名称；开启后会额外扫描正文中的名称。",
              )
            }}
          </p>
        </div>
        <div class="match-pills">
          <button
            v-for="opt in ['预设', '人设']"
            :key="opt"
            type="button"
            class="toggle-pill"
            :class="{ 'toggle-pill--active': promptBodyMatch.includes(opt) }"
            @click="toggleBodyMatch(opt)"
          >
            <v-icon
              :icon="promptBodyMatch.includes(opt) ? '$check' : '$plus'"
              size="16"
            />
            <span>匹配{{ opt }}</span>
          </button>
        </div>
      </div>
    </section>

        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
    <!-- Tabbed Preset & Persona Manager (Paginated + Search + Batch) -->
    <section class="stat-card panel-card">
      <div class="card-head">
        <div>
          <div class="eyebrow-label">{{ activeKind === "preset" ? "Presets" : "Personas" }}</div>
          <h2 class="section-title">{{ activeKind === "preset" ? "预设" : "人设" }} · {{ activeKind === "preset" ? presetList.length : personaList.length }}</h2>
          <p class="section-subtitle">
            {{
              activeKind === "preset"
                ? t(
                    "config.templates.presetsHint",
                    "可复用的风格/画风预设，支持预设提示词、默认比例/分辨率和参考图。",
                  )
                : t(
                    "config.templates.personasHint",
                    "配置固定人物外观描述与角色参考图，方便自拍、头像或角色出镜场景直接调用。",
                  )
            }}
          </p>
        </div>

        <v-btn
          color="primary"
          variant="flat"
          rounded="lg"
          prepend-icon="$plus"
          @click="openEditor(activeKind, -1)"
        >
          {{
            activeKind === "preset"
              ? t("config.templates.addPreset", "新增预设")
              : t("config.templates.addPersona", "新增人设")
          }}
        </v-btn>
      </div>

      <!-- Search + Filter + Page Size Toolbar -->
      <div class="tpl-toolbar">
        <v-text-field
          v-model="keyword"
          :placeholder="
            activeKind === 'preset'
              ? '搜索预设名称、提示词、比例或分辨率'
              : '搜索人设名称或人物外观描述'
          "
          prepend-inner-icon="$search"
          variant="outlined"
          density="comfortable"
          hide-details
          clearable
          class="tpl-toolbar__search"
        />

        <div class="tpl-toolbar__right">
          <div class="range-switch">
            <button
              v-for="tab in imageFilterTabs"
              :key="tab.value"
              type="button"
              class="range-chip"
              :class="{ active: imageFilter === tab.value }"
              @click="imageFilter = tab.value"
            >
              {{ tab.label }}
            </button>
          </div>

          <v-select
            v-model="pageSize"
            :items="PAGE_SIZE_OPTIONS"
            item-title="title"
            item-value="value"
            density="compact"
            variant="outlined"
            hide-details
            class="tpl-toolbar__size"
          />
        </div>
      </div>

      <!-- Selection Strip -->
      <div v-if="currentList.length" class="select-bar">
        <div class="select-bar__left">
          <v-checkbox
            :model-value="allPageSelected"
            :indeterminate="somePageSelected && !allPageSelected"
            :disabled="!pagedItems.length"
            density="compact"
            hide-details
            @update:model-value="toggleSelectPage"
          />
          <span class="select-bar__text">
            <template v-if="selectedIndices.length">
              已选择 <strong>{{ selectedIndices.length }}</strong> 项
            </template>
            <template v-else>
              共 {{ filteredItems.length }} 项（当前第 {{ currentPage }} / {{ totalPages }} 页），勾选卡片可批量管理
            </template>
          </span>
          <v-btn
            v-if="
              filteredItems.length > pagedItems.length &&
              selectedIndices.length < filteredItems.length
            "
            size="small"
            variant="text"
            color="primary"
            @click="selectAllFiltered"
          >
            全选全部 {{ filteredItems.length }} 项
          </v-btn>
          <v-btn
            v-if="selectedIndices.length"
            size="small"
            variant="text"
            @click="selectedIndices = []"
          >
            取消选择
          </v-btn>
        </div>
      </div>

      <!-- Batch Operations Bar -->
      <div v-if="selectedIndices.length" class="batch-bar">
        <template v-if="activeKind === 'preset'">
          <div class="batch-bar__group">
            <span class="batch-bar__label">批量尺寸覆盖</span>
            <v-select
              v-model="batchAspectRatio"
              :items="batchAspectRatioItems"
              item-title="title"
              item-value="value"
              density="compact"
              variant="outlined"
              hide-details
              class="batch-bar__select"
            />
            <v-select
              v-model="batchResolution"
              :items="batchResolutionItems"
              item-title="title"
              item-value="value"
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
              :disabled="batchAspectRatio === '__keep__' && batchResolution === '__keep__'"
              @click="applyBatchPresetSize"
            >
              应用尺寸
            </v-btn>
          </div>
          <div class="batch-bar__divider" />
        </template>

        <div class="batch-bar__group">
          <v-btn
            color="error"
            variant="tonal"
            size="small"
            rounded="lg"
            prepend-icon="$delete"
            @click="confirmBatchDelete = true"
          >
            批量删除 ({{ selectedIndices.length }})
          </v-btn>
        </div>
      </div>

      <!-- Empty State -->
      <div v-if="!pagedItems.length" class="empty-state centered">
        {{
          currentList.length
            ? "没有符合搜索条件的模板"
            : activeKind === "preset"
              ? t("config.templates.noPresets", "暂无预设模板")
              : t("config.templates.noPersonas", "暂无人设模板")
        }}
      </div>

      <!-- Paginated Template Grid -->
      <div v-else class="tpl-grid">
        <div
          v-for="entry in pagedItems"
          :key="`${activeKind}-${entry.index}`"
          class="tpl-card"
          :class="{ 'tpl-card--selected': selectedIndexSet.has(entry.index) }"
        >
          <div class="tpl-card__head">
            <div class="tpl-card__head-left">
              <v-checkbox
                :model-value="selectedIndexSet.has(entry.index)"
                density="compact"
                hide-details
                @update:model-value="toggleSelectIndex(entry.index)"
              />
              <div class="tpl-card__title" :title="entry.name">
                {{ entry.name || "未命名" }}
              </div>
            </div>
            <div class="tpl-card__actions">
              <v-btn
                icon="$edit"
                size="x-small"
                variant="text"
                title="编辑"
                @click="openEditor(activeKind, entry.index)"
              />
              <v-btn
                icon="$copy"
                size="x-small"
                variant="text"
                title="复制"
                @click="duplicateItem(activeKind, entry.index)"
              />
              <v-btn
                icon="$delete"
                size="x-small"
                variant="text"
                color="error"
                title="删除"
                @click="removeItem(entry.index)"
              />
            </div>
          </div>

          <div class="tpl-card__body">
            <div v-if="entry.image" class="tpl-thumb">
              <img
                v-if="previews[entry.image]"
                :src="previews[entry.image]"
                :alt="entry.name"
              />
              <v-icon v-else icon="$image" size="22" />
            </div>
            <div class="tpl-card__content">
              <div
                v-if="entry.aspectRatio || entry.resolution || entry.image"
                class="tpl-card__badges"
              >
                <span v-if="entry.aspectRatio" class="tpl-badge">
                  {{ entry.aspectRatio }}
                </span>
                <span v-if="entry.resolution" class="tpl-badge">
                  {{ entry.resolution }}
                </span>
                <span v-if="entry.image" class="tpl-badge tpl-badge--primary">
                  {{ entry.imageCount ? entry.imageCount + " 张参考图" : "有参考图" }}
                </span>
              </div>
              <div v-if="entry.model" class="text-body-2 text-truncate" :title="entry.model">
                <span v-if="!models.includes(entry.model)" class="text-warning">模型不可用 · </span>{{ entry.model }}
                <div class="section-subtitle">{{ bindingPolicy }}</div>
              </div>
              <div v-if="entry.commands" class="text-primary text-body-2" style="overflow-wrap:anywhere">{{entry.commands}}</div>
              <div class="tpl-card__prompt prompt-clamp" :title="entry.prompt">
                {{ entry.prompt || (entry.image ? "（仅参考图）" : "（无提示词）") }}
              </div>
              <v-btn class="mt-2" variant="tonal" color="primary" size="small" :disabled="!entry.name || (!!entry.model && !models.includes(entry.model))"
                @click="emit('generate', { kind: activeKind, name: entry.name })">带入生成</v-btn>
            </div>
          </div>
        </div>
      </div>

      <!-- Pagination Footer -->
      <div v-if="totalPages > 1" class="pager-bar">
        <span class="pager-bar__info">
          显示第 {{ (currentPage - 1) * pageSize + 1 }} -
          {{ Math.min(currentPage * pageSize, filteredItems.length) }} 项，共
          {{ filteredItems.length }} 项
        </span>
        <div class="pager-bar__btns">
          <v-btn
            variant="tonal"
            size="small"
            rounded="lg"
            :disabled="currentPage <= 1"
            @click="currentPage -= 1"
          >
            上一页
          </v-btn>
          <span class="pager-bar__page">
            {{ currentPage }} / {{ totalPages }}
          </span>
          <v-btn
            variant="tonal"
            size="small"
            rounded="lg"
            :disabled="currentPage >= totalPages"
            @click="currentPage += 1"
          >
            下一页
          </v-btn>
        </div>
      </div>
    </section>

    <!-- Template Editor Dialog -->
    <v-dialog :persistent="busy" v-model="editor.open" max-width="680" scrollable>
      <v-card :inert="busy" :loading="busy" class="ig-dialog-card">
        <div class="ig-dialog-head">
          <div>
            <h3 class="ig-dialog-title">
              {{
                editor.kind === "preset"
                  ? editor.index >= 0
                    ? "编辑预设模板"
                    : "新增预设模板"
                  : editor.index >= 0
                    ? "编辑人设模板"
                    : "新增人设模板"
              }}
            </h3>
            <p class="ig-dialog-subtitle">
              {{
                editor.kind === "preset"
                  ? "配置可复用的画风或场景预设，支持预设提示词、默认尺寸与参考图。"
                  : "配置固定人物外观描述与角色参考图。"
              }}
            </p>
          </div>
          <v-btn
            icon="$close"
            variant="text"
            size="small"
            @click="editor.open = false"
          />
        </div>

        <v-card-text class="ig-dialog-body">
          <div class="editor-stack">
            <ConfigField
              :label="editor.kind === 'preset' ? '预设名称' : '人设名称'"
              required
            >
              <v-text-field
                v-model="editor.name"
                :placeholder="
                  editor.kind === 'preset'
                    ? '例如: 日系插画 / 胶片质感'
                    : '例如: 小雪 / 看板娘'
                "
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>

            <ConfigField label="模板指令名" description="开启后默认使用模板名称。自定义名称按回车确认，不带 /。">
              <v-combobox v-model="editor.commands"
                multiple chips closable-chips label="指令名称（可多填）"
                :placeholder="editor.name || '留空沿用模板名称'" variant="outlined" density="comfortable"
                :error-messages="shortcutError"
                :hint="'示例：/' + (editor.commands[0] || editor.name || '模板名') + ' 森林夜景'" persistent-hint />
            </ConfigField>
            <ConfigField label="绑定生图模型"  :description="'本次指定优先，其次为预设、人设。留空继承。绑定后' + bindingPolicy + '。'">
              <v-autocomplete v-model="editor.model" :items="props.models" clearable
                placeholder="跟随会话或默认模型" variant="outlined" density="comfortable" hide-details />
            </ConfigField>
            <ConfigField
              :label="editor.kind === 'preset' ? '预设提示词' : '人设描述'"
              :description="
                editor.kind === 'preset'
                  ? '命中该预设时自动拼接进提示词。'
                  : '命中该人设时自动拼接进提示词。'
              "
            >
              <v-textarea
                v-model="editor.prompt"
                placeholder="输入详细的风格或人物描述"
                rows="5"
                auto-grow
                variant="outlined"
                hide-details
              />
            </ConfigField>

            <div v-if="editor.kind === 'preset'" class="editor-grid">
              <ConfigField label="默认宽高比">
                <v-select
                  v-model="editor.aspectRatio"
                  :items="aspectRatioItems"
                  item-title="title"
                  item-value="value"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
              </ConfigField>
              <ConfigField label="默认分辨率">
                <v-select
                  v-model="editor.resolution"
                  :items="resolutionItems"
                  item-title="title"
                  item-value="value"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
              </ConfigField>
            </div>

            <ConfigField label="参考图（可选）"
              :description="editor.kind === 'persona' ? '可多选上传或逐条添加链接，按列表顺序使用。请留意模型的参考图数量限制。' : '上传一张图片或填写图片链接。'">
              <div v-for="(src, i) in editor.images" :key="i" class="ref-box__row mb-3">
                <div class="tpl-thumb">
                  <img v-if="previews[src]" :src="previews[src]" :alt="'参考图 ' + (i+1)" />
                  <v-icon v-else icon="$image" size="22" />
                </div>
                <div class="ref-box__controls">
                  <v-text-field v-model="editor.images[i]" :label="'参考图 ' + (i+1)" placeholder="https://…"
                    density="compact" variant="outlined" hide-details :disabled="uploading" @blur="ensurePreview(src.trim())" />
                  <div class="ref-box__btns">
                    <template v-if="editor.kind === 'persona'">
                      <v-btn size="small" variant="text" :disabled="uploading || i===0" @click="moveImage(i,-1)">上移</v-btn>
                      <v-btn size="small" variant="text" :disabled="uploading || i===editor.images.length-1" @click="moveImage(i,1)">下移</v-btn>
                    </template>
                    <v-btn size="small" variant="text" color="error" :disabled="uploading" @click="removeImage(i)">移除</v-btn>
                  </div>
                </div>
              </div>
              <div class="ref-box__btns">
                <v-btn variant="tonal" color="primary" prepend-icon="$upload" :loading="uploading" @click="triggerUpload">
                  {{ editor.kind === "persona" ? "上传图片（可多选）" : "上传图片" }}
                </v-btn>
                <v-btn v-if="editor.kind==='persona'" variant="text" :disabled="uploading" @click="editor.images.push('')">添加链接</v-btn>
                <input ref="fileInput" type="file" :multiple="editor.kind==='persona'" accept="image/png,image/jpeg,image/webp"
                  style="display:none" @change="handleFileUpload" />
              </div>
            </ConfigField>
          </div>
        </v-card-text>
        <v-card-actions class="ig-dialog-actions">
          <v-spacer />
          <v-btn variant="text" @click="editor.open = false">取消</v-btn>
          <v-btn
            color="primary"
            variant="tonal"
            :disabled="!canSaveEditor"
            @click="saveEditor"
          >
            保存并生效
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Batch Delete Confirm Dialog -->
    <v-dialog :persistent="busy" v-model="confirmBatchDelete" max-width="440">
      <v-card :inert="busy" :loading="busy" class="ig-dialog-card">
        <div class="ig-dialog-head">
          <h3 class="ig-dialog-title">确认删除</h3>
          <v-btn
            icon="$close"
            variant="text"
            size="small"
            @click="confirmBatchDelete = false"
          />
        </div>
        <v-card-text class="ig-dialog-body">
          确定删除选中的 <strong>{{ selectedIndices.length }}</strong> 个{{
            activeKind === "preset" ? "预设模板" : "人设模板"
          }}吗？删除后立即生效。
        </v-card-text>
        <v-card-actions class="ig-dialog-actions">
          <v-spacer />
          <v-btn variant="text" @click="confirmBatchDelete = false">取消</v-btn>
          <v-btn color="error" variant="tonal" @click="executeBatchDelete">
            确认删除
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { computed, inject, reactive, ref, watch } from "vue";
import { apiGet, uploadFile } from "../../api";
import { t } from "../../i18n";
import { ASPECT_RATIOS, RESOLUTIONS } from "../../utils";
import ConfigField from "./ConfigField.vue";

const ASPECT_RATIO_OPTIONS = [
  { value: "", title: "不覆盖" },
  ...ASPECT_RATIOS.filter((v) => v !== "不指定").map((v) => ({ value: v, title: v })),
];

const RESOLUTION_OPTIONS = [
  { value: "", title: "不覆盖" },
  ...RESOLUTIONS.filter((v) => v !== "不指定").map((v) => ({ value: v, title: v })),
];

const PAGE_SIZE_OPTIONS = [
  { value: 12, title: "12 项 / 页" },
  { value: 24, title: "24 项 / 页" },
  { value: 48, title: "48 项 / 页" },
];

const props = defineProps({
  persist: { type: Function, required: true },
  busy: Boolean,
  allowChannelSwitch: Boolean,
  kind: { type: String, required: true },
  models: { type: Array, default: () => [] },
  modelValue: { type: Object, default: () => ({}) },
});

const emit = defineEmits(["generate"]);
defineExpose({ editing: computed(() => editor.open || confirmBatchDelete.value) });
const notify = inject("notify", () => {});

const bindingPolicy = computed(() => props.allowChannelSwitch ? "允许同名模型跨渠道重试" : "固定当前渠道");
const activeKind = ref(props.kind);
watch(() => props.kind, kind => switchKind(kind));
const keyword = ref("");
const imageFilter = ref("all");
const pageSize = ref(12);
const currentPage = ref(1);
const selectedIndices = ref([]);
watch(() => props.modelValue, () => { selectedIndices.value = []; });
const confirmBatchDelete = ref(false);
const batchAspectRatio = ref("__keep__");
const batchResolution = ref("__keep__");

const previews = reactive({});
const loadingPreviews = new Set();
const uploading = ref(false);
const fileInput = ref(null);

const editor = reactive({
  open: false,
  kind: "preset",
  model: "",
  index: -1,
  name: "",
  prompt: "",
  aspectRatio: "",
  resolution: "",
  images: [""],
  shortcutEnabled: false,
  commands: [],
});

const aspectRatioItems = ASPECT_RATIO_OPTIONS;
const resolutionItems = RESOLUTION_OPTIONS;
const batchAspectRatioItems = [
  { value: "__keep__", title: "比例：保持原样" },
  ...ASPECT_RATIO_OPTIONS,
];
const batchResolutionItems = [
  { value: "__keep__", title: "分辨率：保持原样" },
  ...RESOLUTION_OPTIONS,
];

const promptBodyMatch = computed(() => props.modelValue?.prompt_body_template_match || []);
const presetList = computed(() => props.modelValue?.preset_templates || []);
const personaList = computed(() => props.modelValue?.personas || []);
const currentList = computed(() =>
  activeKind.value === "preset" ? presetList.value : personaList.value,
);

const selectedIndexSet = computed(() => new Set(selectedIndices.value));

function imageList(raw) {
  const values = Array.isArray(raw) ? raw : [raw];
  return [...new Set(values.map(v => String(typeof v === "string" ? v : v?.path || v?.file || v?.url || v?.name || "").trim()).filter(Boolean))];
}
function firstImage(raw) { return imageList(raw)[0] || ""; }
function moveImage(i, delta) {
  const items = editor.images;
  items.splice(i + delta, 0, items.splice(i, 1)[0]);
}
function removeImage(i) {
  editor.images.splice(i, 1);
  if (!editor.images.length) editor.images.push("");
}
const legacyActive = computed(() => [...presetList.value, ...personaList.value].filter(t => t.shortcut_enabled).length);
const shortcutsEnabled = computed(() => props.modelValue?.shortcuts_enabled ?? (legacyActive.value > 0));
const legacyMixed = computed(() => props.modelValue?.shortcuts_enabled == null && legacyActive.value > 0 &&
  legacyActive.value < presetList.value.length + personaList.value.length);
const shortcutError = computed(() => {
  if (!(props.modelValue?.shortcuts_enabled ?? editor.shortcutEnabled)) return "";
  const names = editor.commands.length ? editor.commands : [editor.name.trim()];
  if (names.some(s => !/^[\p{L}\p{N}_.-]{1,64}$/u.test(s))) return "请输入 1–64 位文字、数字、点、短横线或下划线，不带前缀";
  return new Set(names.map(s => s.toLowerCase())).size === names.length ? "" : "指令名称重复";
});
function commandsFor(item, name) {
  return (props.modelValue?.shortcuts_enabled ?? item.shortcut_enabled) ? (item.shortcut_commands?.length ? item.shortcut_commands : [name]).map(v => "/"+v).join(" · ") : "";
}

const normalizedItems = computed(() =>
  currentList.value.map((item, index) => {
    if (activeKind.value === "preset") {
      return {
        index,
        model: item.model,
        name: item.preset_name || item.name || "",
        commands: commandsFor(item,item.preset_name || item.name),
        prompt: item.preset_prompt || item.prompt || "",
        aspectRatio: item.preset_aspect_ratio || item.aspect_ratio || "",
        resolution: item.preset_resolution || item.resolution || "",
        image: firstImage(item.preset_image || item.image || item.reference_image),
      };
    }
    return {
      index,
      model: item.model,
      name: item.persona_name || item.name || "",
        commands: commandsFor(item,item.persona_name || item.name),
      prompt: item.persona_prompt || item.prompt || "",
      aspectRatio: "",
      resolution: "",
      image: firstImage(item.persona_image || item.image || item.reference_image),
      imageCount: imageList(item.persona_image || item.image || item.reference_image).length,
    };
  }),
);

const withImageCount = computed(
  () => normalizedItems.value.filter((item) => Boolean(item.image)).length,
);

const imageFilterTabs = computed(() => [
  { value: "all", label: `全部 (${normalizedItems.value.length})` },
  { value: "with_image", label: `有参考图 (${withImageCount.value})` },
  {
    value: "text_only",
    label: `纯文本 (${normalizedItems.value.length - withImageCount.value})`,
  },
]);

const filteredItems = computed(() => {
  const q = keyword.value.trim().toLowerCase();
  return normalizedItems.value.filter((item) => {
    if (imageFilter.value === "with_image" && !item.image) {
      return false;
    }
    if (imageFilter.value === "text_only" && item.image) {
      return false;
    }
    if (!q) {
      return true;
    }
    return [item.name, item.prompt, item.aspectRatio, item.resolution]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });
});

const totalPages = computed(() =>
  Math.max(1, Math.ceil(filteredItems.value.length / pageSize.value)),
);

const pagedItems = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value;
  return filteredItems.value.slice(start, start + pageSize.value);
});

const allPageSelected = computed(
  () =>
    pagedItems.value.length > 0 &&
    pagedItems.value.every((entry) => selectedIndexSet.value.has(entry.index)),
);

const somePageSelected = computed(() =>
  pagedItems.value.some((entry) => selectedIndexSet.value.has(entry.index)),
);

watch([keyword, imageFilter, pageSize], () => {
  currentPage.value = 1;
});

watch(totalPages, (pages) => {
  if (currentPage.value > pages) {
    currentPage.value = pages;
  }
});

watch(
  pagedItems,
  (entries) => {
    for (const entry of entries) {
      if (entry.image) {
        ensurePreview(entry.image);
      }
    }
  },
  { immediate: true },
);

function switchKind(kind) {
  if (activeKind.value === kind) {
    return;
  }
  activeKind.value = kind;
  keyword.value = "";
  imageFilter.value = "all";
  currentPage.value = 1;
  selectedIndices.value = [];
  batchAspectRatio.value = "__keep__";
  batchResolution.value = "__keep__";
}

function toggleBodyMatch(opt) {
  const current = [...promptBodyMatch.value];
  const idx = current.indexOf(opt);
  if (idx >= 0) {
    current.splice(idx, 1);
  } else {
    current.push(opt);
  }
  props.persist({
    ...props.modelValue,
    prompt_body_template_match: current,
  });
}

function toggleSelectIndex(index) {
  const next = new Set(selectedIndices.value);
  if (next.has(index)) {
    next.delete(index);
  } else {
    next.add(index);
  }
  selectedIndices.value = [...next];
}

function toggleSelectPage() {
  const next = new Set(selectedIndices.value);
  if (allPageSelected.value) {
    for (const entry of pagedItems.value) {
      next.delete(entry.index);
    }
  } else {
    for (const entry of pagedItems.value) {
      next.add(entry.index);
    }
  }
  selectedIndices.value = [...next];
}

function selectAllFiltered() {
  selectedIndices.value = filteredItems.value.map((entry) => entry.index);
}

async function applyBatchPresetSize() {
  if (activeKind.value !== "preset" || !selectedIndices.value.length) {
    return;
  }
  const targets = selectedIndexSet.value;
  const next = presetList.value.map((item, idx) => {
    if (!targets.has(idx)) {
      return item;
    }
    return {
      ...item,
      preset_aspect_ratio:
        batchAspectRatio.value === "__keep__"
          ? item.preset_aspect_ratio || item.aspect_ratio || ""
          : batchAspectRatio.value,
      preset_resolution:
        batchResolution.value === "__keep__"
          ? item.preset_resolution || item.resolution || ""
          : batchResolution.value,
    };
  });
  if (!await props.persist({ ...props.modelValue, preset_templates: next })) return;
  notify(`已批量更新 ${targets.size} 个预设的尺寸设置`);
  batchAspectRatio.value = "__keep__";
  batchResolution.value = "__keep__";
}

async function executeBatchDelete() {
  const toDelete = selectedIndexSet.value;
  if (activeKind.value === "preset") {
    const next = presetList.value.filter((_, idx) => !toDelete.has(idx));
    if (!await props.persist({ ...props.modelValue, preset_templates: next })) return;
  } else {
    const next = personaList.value.filter((_, idx) => !toDelete.has(idx));
    if (!await props.persist({ ...props.modelValue, personas: next })) return;
  }
  const removedCount = toDelete.size;
  selectedIndices.value = [];
  confirmBatchDelete.value = false;
  notify(`已删除 ${removedCount} 项`);
}

const canSaveEditor = computed(
  () =>
    !uploading.value && !shortcutError.value && editor.name.trim().length > 0 &&
    (Boolean(editor.model) || editor.prompt.trim().length > 0 ||
      editor.images.some(src => src.trim()) ||
      (editor.kind === "preset" &&
        (editor.aspectRatio || editor.resolution))),
);

async function ensurePreview(path) {
  if (!path || previews[path] || loadingPreviews.has(path)) {
    return;
  }
  if (
    path.startsWith("http://") ||
    path.startsWith("https://") ||
    path.startsWith("data:")
  ) {
    previews[path] = path;
    return;
  }
  loadingPreviews.add(path);
  try {
    const res = await apiGet("page/config/files/preview", { path });
    if (res?.data_url) {
      previews[path] = res.data_url;
    }
  } catch {
    // Missing or unreadable file falls back to placeholder icon.
  } finally {
    loadingPreviews.delete(path);
  }
}

function openEditor(kind, index) {
  editor.kind = kind;
  editor.index = index;
  const current = (kind === "preset" ? presetList : personaList).value[index];
  editor.shortcutEnabled = current?.shortcut_enabled === true;
  editor.commands = [...(current?.shortcut_commands || [])];
  if (kind === "preset" && index >= 0) {
    const item = presetList.value[index];
    editor.model = item.model || "";
    editor.name = item.preset_name || item.name || "";
    editor.prompt = item.preset_prompt || item.prompt || "";
    editor.aspectRatio = item.preset_aspect_ratio || item.aspect_ratio || "";
    editor.resolution = item.preset_resolution || item.resolution || "";
    editor.images = [firstImage(item.preset_image || item.image || item.reference_image)];
  } else if (kind === "persona" && index >= 0) {
    const item = personaList.value[index];
    editor.model = item.model || "";
    editor.name = item.persona_name || item.name || "";
    editor.prompt = item.persona_prompt || item.prompt || "";
    editor.aspectRatio = "";
    editor.resolution = "";
    editor.images = imageList(item.persona_image || item.image || item.reference_image);
  } else {
    editor.model = "";
    editor.name = "";
    editor.prompt = "";
    editor.aspectRatio = "";
    editor.resolution = "";
    editor.images = [""];
  }
  if (!editor.images.length) editor.images.push("");
  editor.images.filter(Boolean).forEach(src => ensurePreview(src));
  editor.open = true;
}

function triggerUpload() {
  fileInput.value?.click();
}

async function handleFileUpload(event) {
  const files = Array.from(event.target.files || []);
  if (!files.length || uploading.value) return;
  const target = editor.images;
  const kind = editor.kind;
  uploading.value = true;
  try {
    for (const file of files) {
      const res = await uploadFile("page/config/files/upload/" + kind, file);
      if (target !== editor.images || !editor.open) return;
      if (!res.path) throw Error("未取得参考图路径");
      if (kind === "preset" || (target.length === 1 && !target[0].trim())) target[0] = res.path;
      else target.push(res.path);
      if (res.data_url) previews[res.path] = res.data_url;
    }
    notify("已上传 " + files.length + " 张参考图");
  } catch (error) {
    notify(error?.message || "上传失败", "error");
  } finally {
    uploading.value = false;
    if (event.target) {
      event.target.value = "";
    }
  }
}

async function saveEditor() {
  const field = editor.kind === "preset" ? "preset_name" : "persona_name";
  if (currentList.value.some((row,i) => i !== editor.index && (row[field] || row.name) === editor.name.trim())) {
    notify("同类模板名称重复，请更换名称", "error");
    return;
  }
  const images = imageList(editor.images);
  if (editor.kind === "preset") {
    const entry = {
      __template_key: "preset",
      model: editor.model || "",
      shortcut_enabled: editor.shortcutEnabled,
      shortcut_commands: [...editor.commands],
      preset_name: editor.name.trim(),
      preset_prompt: editor.prompt.trim(),
      preset_aspect_ratio: editor.aspectRatio || "",
      preset_resolution: editor.resolution || "",
      preset_image: images.slice(0, 1),
    };
    const next = [...presetList.value];
    if (editor.index >= 0) {
      next[editor.index] = entry;
    } else {
      next.push(entry);
    }
    if (!await props.persist({ ...props.modelValue, preset_templates: next })) return;
  } else {
    const entry = {
      __template_key: "persona",
      model: editor.model || "",
      shortcut_enabled: editor.shortcutEnabled,
      shortcut_commands: [...editor.commands],
      persona_name: editor.name.trim(),
      persona_prompt: editor.prompt.trim(),
      persona_image: images,
    };
    const next = [...personaList.value];
    if (editor.index >= 0) {
      next[editor.index] = entry;
    } else {
      next.push(entry);
    }
    if (!await props.persist({ ...props.modelValue, personas: next })) return;
  }
  editor.open = false;
  notify("模板已保存");
}

async function duplicateItem(kind, index) {
  const next = [...currentList.value];
  const copy = JSON.parse(JSON.stringify(next[index]));
  const field = kind === "preset" ? "preset_name" : "persona_name";
  const names = new Set(next.map(row => row[field] || row.name));
  const base = (copy[field] || copy.name || "模板") + "_copy";
  delete copy.name;
  copy[field] = base;
  for (let n = 2; names.has(copy[field]); n++) copy[field] = base + "_" + n;
  copy.shortcut_enabled = false;
  copy.shortcut_commands = [];
  next.splice(index + 1, 0, copy);
  const key = kind === "preset" ? "preset_templates" : "personas";
  if (await props.persist({ ...props.modelValue, [key]: next })) selectedIndices.value = [];
}

function removeItem(index) {
  selectedIndices.value = [index];
  confirmBatchDelete.value = true;
}
</script>

<style scoped>
.match-pills {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.toggle-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 38px;
  padding: 0 15px;
  border-radius: 12px;
  border: 1.5px solid var(--stats-border-strong);
  background: var(--stats-surface);
  color: var(--stats-muted);
  font-family: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}

.toggle-pill--active {
  border-color: rgb(var(--v-theme-primary));
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.tpl-tab-row {
  margin-top: 4px;
  margin-bottom: 4px;
}

.tpl-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.tpl-toolbar__search {
  flex: 1 1 260px;
  max-width: 440px;
}

.tpl-toolbar__right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.tpl-toolbar__size {
  width: 132px;
}

.batch-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 16px;
  border-radius: 14px;
  border: 1px solid rgba(var(--v-theme-primary), 0.35);
  background: rgba(var(--v-theme-primary), 0.05);
  margin-bottom: 16px;
}

.batch-bar__label {
  font-size: 13px;
  font-weight: 600;
  color: var(--stats-muted);
}

.batch-bar__select {
  width: 164px;
}

.tpl-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 14px;
}

.tpl-card {
  padding: 16px 18px;
  border-radius: 16px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition:
    border-color 0.14s ease,
    box-shadow 0.14s ease;
}

.tpl-card--selected {
  border-color: rgb(var(--v-theme-primary));
  box-shadow: 0 0 0 2px rgba(var(--v-theme-primary), 0.18);
}

.tpl-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.tpl-card__head-left {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1 1 auto;
}

.tpl-card__title {
  font-size: 15.5px;
  font-weight: 650;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tpl-card__actions {
  display: flex;
  gap: 2px;
  flex-shrink: 0;
}

.tpl-card__body {
  display: flex;
  gap: 14px;
  align-items: flex-start;
}

.tpl-thumb {
  width: 62px;
  height: 62px;
  border-radius: 12px;
  overflow: hidden;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  background: rgba(var(--v-theme-on-surface), 0.06);
}

.tpl-thumb--lg {
  width: 84px;
  height: 84px;
}

.tpl-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.tpl-card__content {
  min-width: 0;
  flex: 1 1 auto;
}

.tpl-card__badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 7px;
}

.tpl-badge {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  background: rgba(var(--v-theme-on-surface), 0.07);
  color: var(--stats-muted);
}

.tpl-badge--primary {
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.tpl-card__prompt {
  font-size: 13.5px;
  color: var(--stats-muted);
  line-height: 1.55;
}

.pager-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--stats-border);
}

.pager-bar__info {
  font-size: 13.5px;
  color: var(--stats-muted);
}

.pager-bar__btns {
  display: flex;
  align-items: center;
  gap: 10px;
}

.pager-bar__page {
  font-size: 13.5px;
  font-weight: 600;
  min-width: 56px;
  text-align: center;
}

.editor-stack {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.editor-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.ref-box__row {
  display: flex;
  gap: 14px;
  align-items: flex-start;
}

.ref-box__controls {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ref-box__btns {
  display: flex;
  gap: 8px;
  align-items: center;
}
</style>
