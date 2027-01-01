<template>
  <div :class="{ capabilities: !override && page !== 'basic' }">
    <!-- Provider Override Mode -->
    <template v-if="override">
      <FormField
        kind="select"
        label="添加覆盖项"
        :items="available"
        :model-value="null"
        placeholder="选择需要单独设置的属性"
        @update:model-value="addOverride"
        class="mb-4"
      />
      <p v-if="!overrideFields.length" class="text-medium-emphasis">
        使用模型默认配置
      </p>
      <div v-else>
        <div v-for="k in overrideFields" :key="k" class="override-row">
          <strong>{{ labels[k] }}</strong>
          <span class="text-medium-emphasis"
            >默认 · {{ display(k, defaults[k]) }}</span
          >
          <div
            v-if="k in flags"
            class="d-flex align-center justify-end flex-grow-1"
          >
            <v-switch
              class="flex-grow-0"
              color="primary"
              inset
              hide-details
              :aria-label="labels[k]"
              :model-value="enabled(k)"
              @update:model-value="set(k, $event)"
            />
          </div>
          <FormField
            v-else-if="lists.includes(k)"
            kind="combobox"
            :aria-label="labels[k]"
            :items="presetItems[k] || []"
            multiple
            chips
            closable-chips
            hide-details
            :model-value="row[k] || []"
            @update:model-value="set(k, $event)"
          />
          <FormField
            v-else-if="choices[k]"
            kind="select"
            :items="choices[k]"
            :aria-label="labels[k]"
            hide-details
            :model-value="row[k] ?? defaults[k]"
            @update:model-value="set(k, $event)"
          />
          <FormField
            v-else
            kind="text-field"
            :aria-label="labels[k]"
            :type="limits.includes(k) ? 'number' : 'text'"
            min="0"
            hide-details
            :model-value="row[k]"
            @update:model-value="
              set(
                k,
                $event !== '' && limits.includes(k) ? Number($event) : $event,
              )
            "
          />
          <v-btn
            variant="text"
            size="small"
            icon="$close"
            :aria-label="'移除' + labels[k]"
            @click="
              extra.delete(k);
              set(k, null);
            "
          />
        </div>
      </div>
    </template>

    <!-- Basic Info Page -->
    <template v-else-if="page === 'basic'">
      <div class="cfg-grid">
        <ConfigField
          label="显示名称"
          description="优先展示在控制台和选择器中的名称，留空则显示模型 ID。"
        >
          <FormField
            kind="text-field"
            placeholder="例如：GPT Image 2.6"
            hide-details
            :model-value="row.display_name"
            @update:model-value="set('display_name', $event)"
          />
        </ConfigField>

        <ConfigField
          label="模型别名"
          description="用于在 /生图 指令中快速指定该模型，例如设置别名 gpt 后可输入 /生图 [gpt] 一只猫。输入后按回车添加。开启模型自动指令后，别名也可直接用作 /gpt 一只猫。"
        >
          <FormField
            kind="combobox"
            placeholder="输入别名后按回车"
            multiple
            chips
            closable-chips
            hide-details
            :model-value="row.aliases || []"
            @update:model-value="set('aliases', $event)"
          />
        </ConfigField>
      </div>
    </template>

    <!-- Capabilities & Output Specs Page -->
    <template v-else>
      <div class="ability-switches">
        <div
          v-for="k in ['text_to_image', 'references', 'gif']"
          :key="k"
          class="switch-line"
        >
          <span class="switch-line__label">{{ labels[k] }}</span>
          <v-switch
            class="flex-grow-0"
            color="primary"
            inset
            hide-details
            :aria-label="labels[k]"
            :model-value="enabled(k)"
            @update:model-value="set(k, $event)"
          />
        </div>
      </div>

      <template v-if="enabled('references')">
        <h4 class="spec-heading">参考图数量</h4>
        <div class="cfg-grid">
          <ConfigField
            label="最少参考图"
            description="有参考图请求时的最少张数，留空或填 0 表示不限制。"
          >
            <FormField
              kind="text-field"
              type="number"
              min="0"
              placeholder="0 表示不限制"
              hide-details
              :model-value="row.min_refs"
              @update:model-value="
                set('min_refs', $event !== '' ? Number($event) : $event)
              "
            />
          </ConfigField>
          <ConfigField
            label="最多参考图"
            description="单次请求允许传入的最大参考图张数，留空表示跟随协议默认。"
          >
            <FormField
              kind="text-field"
              type="number"
              min="0"
              placeholder="留空跟随协议默认"
              hide-details
              :model-value="row.max_refs"
              @update:model-value="
                set('max_refs', $event !== '' ? Number($event) : $event)
              "
            />
          </ConfigField>
        </div>
      </template>

      <h4 class="spec-heading">输出规格</h4>
      <div class="spec-list">
        <!-- Aspect Ratio Row -->
        <div class="spec-card">
          <div class="spec-card__toggle">
            <span class="spec-card__title">支持宽高比</span>
            <v-switch
              class="flex-grow-0"
              color="primary"
              inset
              hide-details
              aria-label="支持宽高比"
              :model-value="enabled('supports_ratio')"
              @update:model-value="set('supports_ratio', $event)"
            />
          </div>
          <div class="spec-card__control">
            <ConfigField
              v-if="enabled('supports_ratio')"
              label="允许的宽高比"
              description="留空表示不额外限制；可从下拉列表多选，也可输入自定义比例后按回车。"
            >
              <FormField
                kind="combobox"
                :items="presetItems.aspect_ratios"
                placeholder="留空不限，可下拉选择或输入"
                multiple
                chips
                closable-chips
                hide-details
                :model-value="row.aspect_ratios || []"
                @update:model-value="set('aspect_ratios', $event)"
              />
            </ConfigField>
            <span v-else class="spec-card__off">已关闭宽高比参数</span>
          </div>
        </div>

        <!-- Resolution Row -->
        <div class="spec-card">
          <div class="spec-card__toggle">
            <span class="spec-card__title">支持分辨率</span>
            <v-switch
              class="flex-grow-0"
              color="primary"
              inset
              hide-details
              aria-label="支持分辨率"
              :model-value="enabled('supports_resolution')"
              @update:model-value="set('supports_resolution', $event)"
            />
          </div>
          <div class="spec-card__control">
            <ConfigField
              v-if="enabled('supports_resolution')"
              label="允许的分辨率"
              description="留空表示不额外限制；可从下拉列表多选，也可输入自定义分辨率后按回车。"
            >
              <FormField
                kind="combobox"
                :items="presetItems.resolutions"
                placeholder="留空不限，可下拉选择或输入"
                multiple
                chips
                closable-chips
                hide-details
                :model-value="row.resolutions || []"
                @update:model-value="set('resolutions', $event)"
              />
            </ConfigField>
            <span v-else class="spec-card__off">已关闭分辨率参数</span>
          </div>
        </div>

        <!-- Pixel Size Row -->
        <div class="spec-card">
          <div class="spec-card__toggle">
            <span class="spec-card__title">支持像素尺寸</span>
            <v-switch
              class="flex-grow-0"
              color="primary"
              inset
              hide-details
              aria-label="支持像素尺寸"
              :model-value="enabled('supports_pixels')"
              @update:model-value="set('supports_pixels', $event)"
            />
          </div>
          <div class="spec-card__control">
            <div v-if="enabled('supports_pixels')" class="spec-card__pair">
              <ConfigField
                label="允许的像素尺寸"
                description="留空表示不额外限制；例如输入 1024x1024 后按回车。"
              >
                <FormField
                  kind="combobox"
                  placeholder="例如 1024x1024，留空不限"
                  multiple
                  chips
                  closable-chips
                  hide-details
                  :model-value="row.sizes || []"
                  @update:model-value="set('sizes', $event)"
                />
              </ConfigField>
              <ConfigField
                label="默认像素尺寸"
                description="未指定尺寸时的默认像素值（可选），需与允许列表一致。"
              >
                <FormField
                  kind="text-field"
                  placeholder="例如 1024x1024"
                  hide-details
                  :model-value="row.default_size"
                  @update:model-value="set('default_size', $event)"
                />
              </ConfigField>
            </div>
            <span v-else class="spec-card__off">已关闭直接像素尺寸参数</span>
          </div>
        </div>
      </div>
    </template>

    <v-btn
      v-if="!override && hasPageCustomValues"
      class="mt-4"
      variant="text"
      @click="restore"
      >恢复本页默认值</v-btn
    >
  </div>
</template>

<script setup>
import { computed, reactive } from "vue";
import ConfigField from "./ConfigField.vue";
import { ASPECT_RATIOS, RESOLUTIONS } from "../../utils";

const props = defineProps({
  row: Object,
  page: String,
  defaults: { type: Object, default: () => ({}) },
  override: Boolean,
});
const emit = defineEmits(["update"]);
const extra = reactive(new Set());

const flags = {
  text_to_image: "文生图",
  references: "图生图",
  gif: "GIF 生成",
  supports_ratio: "支持宽高比",
  supports_resolution: "支持分辨率",
  supports_pixels: "支持像素尺寸",
  edit: "允许严格编辑",
};
const labels = {
  ...flags,
  display_name: "显示名称",
  aliases: "模型别名",
  min_refs: "最少参考图",
  max_refs: "最多参考图",
  aspect_ratios: "允许的宽高比",
  resolutions: "允许的分辨率",
  sizes: "允许的像素尺寸",
  default_size: "默认像素尺寸",
  size_policy: "尺寸处理",
};
const lists = ["aliases", "aspect_ratios", "resolutions", "sizes"];
const limits = ["min_refs", "max_refs"];
const presetItems = {
  aspect_ratios: ASPECT_RATIOS.filter((v) => v !== "不指定"),
  resolutions: RESOLUTIONS.filter((v) => v !== "不指定"),
};
const choices = {
  size_policy: [
    { title: "自动匹配", value: "nearest" },
    { title: "固定尺寸", value: "fixed" },
    { title: "严格校验", value: "strict" },
  ],
};

const basicKeys = ["display_name", "aliases"];
const abilityKeys = [
  "text_to_image",
  "references",
  "gif",
  "min_refs",
  "max_refs",
  "supports_ratio",
  "aspect_ratios",
  "supports_resolution",
  "resolutions",
  "supports_pixels",
  "sizes",
  "default_size",
];

function enabled(k, v = props.row[k] ?? props.defaults[k]) {
  return k === "references" ? !!v && v !== "none" : !!v;
}

function display(k, v) {
  if (k in flags) return enabled(k, v) ? "开启" : "关闭";
  return (
    choices[k]?.find((x) => x.value === v)?.title ??
    (Array.isArray(v) ? v.join("、") : v) ??
    "未设置"
  );
}

const overrides = Object.keys(labels).filter((k) => !basicKeys.includes(k));
const active = (k) => Object.hasOwn(props.row, k) || extra.has(k);
const overrideFields = computed(() => overrides.filter(active));
const available = computed(() =>
  overrides
    .filter((k) => !active(k))
    .map((value) => ({ value, title: labels[value] })),
);

const hasPageCustomValues = computed(() =>
  (props.page === "basic" ? basicKeys : abilityKeys).some((k) =>
    Object.hasOwn(props.row, k),
  ),
);

function restore() {
  const next = { ...props.row };
  for (const k of props.page === "basic" ? basicKeys : abilityKeys) {
    delete next[k];
  }
  emit("update", next);
}

function addOverride(k) {
  extra.add(k);
  if (k in flags) set(k, enabled(k, props.defaults[k]));
}

function set(k, v) {
  const next = { ...props.row };
  if (k === "references" && v != null) v = v ? "optional" : "none";
  if (v == null || v === "" || (Array.isArray(v) && !v.length)) delete next[k];
  else next[k] = v;
  if (k === "references" && v === "none") {
    delete next.min_refs;
    delete next.max_refs;
    delete next.edit;
  }
  if (
    k === "edit" &&
    v &&
    (next.references ?? props.defaults.references) === "none"
  ) {
    next.references = "optional";
  }
  emit("update", next);
}
</script>

<style scoped>
.ability-switches {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
  gap: 14px;
}

.switch-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border: 1px solid var(--stats-border);
  border-radius: 14px;
  background: var(--stats-surface);
}

.switch-line__label {
  font-size: 14.5px;
  font-weight: 600;
}

.spec-heading {
  margin: 22px 0 12px;
  font-size: 14.5px;
  font-weight: 700;
}

.spec-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.spec-card {
  display: grid;
  grid-template-columns: 200px minmax(0, 1fr);
  align-items: center;
  gap: 16px;
  padding: 14px 16px;
  border: 1px solid var(--stats-border);
  border-radius: 14px;
  background: var(--stats-surface);
}

.spec-card__toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-right: 16px;
  border-right: 1px solid var(--stats-border);
}

.spec-card__title {
  font-size: 14px;
  font-weight: 600;
}

.spec-card__control {
  min-width: 0;
}

.spec-card__pair {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  gap: 14px;
  align-items: start;
}

.spec-card__off {
  font-size: 13px;
  color: var(--stats-muted);
}

@media (max-width: 780px) {
  .spec-card {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }

  .spec-card__toggle {
    padding-right: 0;
    padding-bottom: 10px;
    border-right: 0;
    border-bottom: 1px solid var(--stats-border);
  }

  .spec-card__pair {
    grid-template-columns: minmax(0, 1fr);
  }
}

.override-row {
  display: grid;
  grid-template-columns: 1fr 1fr 2fr auto;
  align-items: center;
  gap: 14px;
  padding: 12px 0;
  border-bottom: 1px solid var(--stats-border);
  overflow-wrap: anywhere;
}

@media (max-width: 720px) {
  .override-row {
    grid-template-columns: 1fr auto;
  }
  .override-row > span {
    grid-row: 2;
  }
  .override-row > button {
    grid-column: 2;
    grid-row: 1;
  }
  .override-row > :nth-child(3) {
    grid-column: 1 / -1;
  }
}
</style>
