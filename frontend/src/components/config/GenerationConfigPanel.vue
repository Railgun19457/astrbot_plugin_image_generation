<template>
  <div class="cfg-stack">
    <section class="stat-card panel-card">
      <div class="card-head compact">
        <h2 class="section-title">默认生图参数</h2>
      </div>

      <div class="cfg-grid">
        <ConfigField
          label="默认宽高比"
          description="选择“不指定”时请求中不携带比例字段。"
        >
          <FormField
            kind="select"
            v-model="config.generation.default_aspect_ratio"
            :items="ASPECT_RATIO_OPTIONS"
            variant="outlined"
            density="comfortable"
            hide-details
          />
        </ConfigField>

        <ConfigField
          label="默认分辨率"
          description="选择“不指定”时请求中不携带分辨率字段。"
        >
          <FormField
            kind="select"
            v-model="config.generation.default_resolution"
            :items="RESOLUTION_OPTIONS"
            variant="outlined"
            density="comfortable"
            hide-details
          />
        </ConfigField>

        <ConfigField
          label="默认出图数量"
          description="未指定数量时单个任务默认生成的图片张数。"
        >
          <FormField
            kind="text-field"
            v-model.number="config.generation.default_image_count"
            type="number"
            :min="1"
            :max="10"
            variant="outlined"
            density="comfortable"
            hide-details
          />
        </ConfigField>

        <ConfigField
          label="单次最大出图数量"
          description="限制单次任务最多生成的图片数，超出自动截断。"
        >
          <FormField
            kind="text-field"
            v-model.number="config.generation.max_image_count"
            type="number"
            :min="1"
            :max="30"
            variant="outlined"
            density="comfortable"
            hide-details
          />
        </ConfigField>

        <ConfigField
          label="单条消息最多图片数"
          description="多图任务超出该值后自动分批发送，结果信息附在最后一批。"
        >
          <FormField
            kind="text-field"
            v-model.number="config.generation.max_images_per_message"
            type="number"
            :min="1"
            :max="30"
            variant="outlined"
            density="comfortable"
            hide-details
          />
        </ConfigField>
      </div>
    </section>

    <section class="stat-card panel-card">
      <div class="card-head compact">
        <h2 class="section-title">消息与结果展示</h2>
      </div>

      <div class="msg-blocks">
        <div class="msg-block">
          <div class="msg-block__head">
            <div class="msg-block__title">
              开始生图提示
              <HelpTip
                text="任务开始时发送给用户的提示模板，留空则不发送；点击下方变量芯片可快速插入。"
              />
            </div>
            <div class="msg-block__actions">
              <v-btn
                size="x-small"
                variant="text"
                color="primary"
                @click="resetStartTemplate"
              >
                恢复默认
              </v-btn>
              <v-btn
                v-if="config.generation.start_task_message_template"
                size="x-small"
                variant="text"
                @click="config.generation.start_task_message_template = ''"
              >
                清空（不发送）
              </v-btn>
            </div>
          </div>

          <FormField
            kind="textarea"
            v-model="config.generation.start_task_message_template"
            placeholder="留空则不发送开始提示"
            rows="3"
            auto-grow
            variant="outlined"
            hide-details
          />

          <div class="placeholder-chips">
            <button
              v-for="ph in START_PLACEHOLDERS"
              :key="ph.token"
              type="button"
              class="ph-chip"
              :title="`插入 ${ph.token}（示例：${ph.sample}）`"
              @click="insertPlaceholder(ph.token)"
            >
              <span class="ph-chip__label">{{ ph.label }}</span>
              <code class="ph-chip__token">{{ ph.token }}</code>
            </button>
          </div>

          <div class="msg-preview">
            <span class="msg-preview__tag">开始提示预览</span>
            <pre v-if="startMessagePreview" class="msg-preview__body">{{
              startMessagePreview
            }}</pre>
            <span v-else class="msg-preview__empty">
              当前留空，开始生图时不发送提示消息
            </span>
          </div>
        </div>

        <v-divider />

        <div class="msg-block">
          <div class="msg-block__head">
            <div class="msg-block__title">
              完成结果附带信息
              <HelpTip
                text="生图成功后附带展示在图片下方的元信息；“用量”仅在开启每日额度时显示。"
              />
            </div>
            <div class="msg-block__actions">
              <v-btn
                size="x-small"
                variant="text"
                color="primary"
                @click="
                  config.generation.result_info_items = [...RESULT_INFO_OPTIONS]
                "
              >
                全选
              </v-btn>
              <v-btn
                v-if="config.generation.result_info_items?.length"
                size="x-small"
                variant="text"
                @click="config.generation.result_info_items = []"
              >
                全不选
              </v-btn>
            </div>
          </div>

          <div class="result-pills">
            <button
              v-for="item in RESULT_INFO_ITEMS"
              :key="item.value"
              type="button"
              class="result-pill"
              :class="{
                'result-pill--active': isResultItemSelected(item.value),
              }"
              @click="toggleResultItem(item.value)"
            >
              <span class="result-pill__check" aria-hidden="true">
                {{ isResultItemSelected(item.value) ? "✓" : "" }}
              </span>
              <span class="result-pill__text">{{ item.label }}</span>
            </button>
          </div>

          <div class="msg-preview">
            <span class="msg-preview__tag">结果附带信息预览</span>
            <pre v-if="resultInfoPreview" class="msg-preview__body">{{
              resultInfoPreview
            }}</pre>
            <span v-else class="msg-preview__empty">
              未勾选任何项，完成后仅发送图片不附带文字信息
            </span>
          </div>
        </div>
      </div>
    </section>

    <section class="stat-card panel-card">
      <h2 class="section-title mb-4">结果投递</h2>
      <v-radio-group v-model="config.generation.agent_delivery" hide-details>
        <v-radio
          v-for="item in delivery"
          :key="item.title"
          :value="item.value"
          color="primary"
          class="border rounded-lg pa-3 mb-2"
          :class="{
            'bg-surface-light': item.value === config.generation.agent_delivery,
          }"
        >
          <template #label>
            <div>
              {{ item.title }}
              <div class="text-body-2 text-medium-emphasis">
                {{ item.text }}
              </div>
            </div>
          </template>
        </v-radio>
      </v-radio-group>
    </section>
  </div>
</template>

<script setup>
import { computed } from "vue";
import HelpTip from "../common/HelpTip.vue";
import ConfigField from "./ConfigField.vue";
import {
  ASPECT_RATIOS as ASPECT_RATIO_OPTIONS,
  RESOLUTIONS as RESOLUTION_OPTIONS,
} from "../../utils";

const props = defineProps({
  config: { type: Object, required: true },
});

const RESULT_INFO_OPTIONS = ["耗时", "模型", "生成数量", "用量", "任务ID"];
const RESULT_INFO_ITEMS = [
  { value: "耗时", label: "耗时", sample: "📊 耗时: 4.28s" },
  { value: "模型", label: "模型", sample: "🤖 模型: GPT Image 2" },
  { value: "生成数量", label: "生成数量", sample: "🖼️ 数量: 2张" },
  { value: "任务ID", label: "任务ID", sample: "🧾 任务ID: a1b2c3d4" },
  { value: "用量", label: "用量", sample: "📈 今日用量: 3/10" },
];
const DEFAULT_START_TEMPLATE =
  "已开始生图任务{reference_images_block}{preset_block}{persona_block}{image_count_block} [任务ID: {task_id}]";

const delivery = [
  {
    title: "AI 决定",
    value: true,
    text: "同时启用生图工具与生图任务工具时，默认由后台回调唤醒 AI，按用户意图预览、筛选或按编号投递；未启用生图任务工具时由插件直接发送。用户明确要求仅生成中间素材时，在支持回调与任务工具的条件下可采用静默素材模式，不主动发送到聊天。",
  },
  {
    title: "插件直接发送",
    value: false,
    text: "默认在任务完成后直接将图片发送到当前会话，不额外唤醒 AI。若已启用生图任务工具且当前会话支持后台回调，用户明确要求静默生成中间素材时仍可按静默模式执行。",
  },
];

const START_PLACEHOLDERS = [
  { token: "{task_id}", label: "任务ID", sample: "a1b2c3d4" },
  { token: "{model}", label: "模型", sample: "GPT Image 2" },
  { token: "{mode}", label: "模式", sample: "图生图" },
  { token: "{image_count_block}", label: "数量块", sample: "[数量: 2张]" },
  { token: "{reference_images_block}", label: "参考图", sample: "[1张参考图]" },
  { token: "{preset_block}", label: "预设", sample: "[预设: 手办化]" },
  { token: "{persona_block}", label: "人设", sample: "[人设: 小明]" },
  { token: "{aspect_ratio}", label: "比例", sample: "16:9" },
  { token: "{resolution}", label: "分辨率", sample: "2K" },
];

function insertPlaceholder(placeholder) {
  const current = String(
    props.config.generation.start_task_message_template || "",
  );
  props.config.generation.start_task_message_template = `${current}${placeholder}`;
}

function resetStartTemplate() {
  props.config.generation.start_task_message_template = DEFAULT_START_TEMPLATE;
}

function isResultItemSelected(val) {
  return (props.config.generation.result_info_items || []).includes(val);
}

function toggleResultItem(val) {
  const list = [...(props.config.generation.result_info_items || [])];
  const idx = list.indexOf(val);
  if (idx >= 0) list.splice(idx, 1);
  else list.push(val);
  props.config.generation.result_info_items = list;
}

const startMessagePreview = computed(() => {
  const raw = String(
    props.config.generation.start_task_message_template || "",
  ).trim();
  if (!raw) return "";
  let out = raw;
  for (const ph of START_PLACEHOLDERS) {
    out = out.replaceAll(ph.token, ph.sample);
  }
  return out;
});

const resultInfoPreview = computed(() => {
  const selected = new Set(props.config.generation.result_info_items || []);
  return RESULT_INFO_ITEMS.filter((item) => selected.has(item.value))
    .map((item) => item.sample)
    .join("\n");
});
</script>

<style scoped>
.cfg-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 20px;
}

.msg-blocks {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.msg-block {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.msg-block__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.msg-block__title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 15px;
  font-weight: 700;
}

.msg-block__actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.placeholder-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.ph-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 9px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  font-size: 12.5px;
  cursor: pointer;
  transition:
    background-color 0.14s ease,
    border-color 0.14s ease;
}

.ph-chip:hover {
  background: var(--stats-soft);
  border-color: rgb(var(--v-theme-primary));
}

.ph-chip__label {
  color: var(--stats-text);
  font-weight: 600;
}

.ph-chip__token {
  color: rgb(var(--v-theme-primary));
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}

.result-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.result-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  border-radius: 11px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  font-size: 13.5px;
  font-weight: 600;
  color: var(--stats-text);
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    color 0.14s ease;
}

.result-pill:hover {
  border-color: var(--stats-border-strong);
}

.result-pill--active {
  border-color: rgb(var(--v-theme-primary));
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.result-pill__check {
  width: 18px;
  height: 18px;
  border-radius: 6px;
  border: 1px solid var(--stats-border-strong);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  background: rgb(var(--v-theme-surface));
}

.result-pill--active .result-pill__check {
  border-color: rgb(var(--v-theme-primary));
  background: rgb(var(--v-theme-primary));
  color: rgb(var(--v-theme-on-primary));
}

.msg-preview {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
}

.msg-preview__tag {
  font-size: 11.5px;
  font-weight: 700;
  color: var(--stats-muted);
}

.msg-preview__body {
  margin: 0;
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--stats-text);
}

.msg-preview__empty {
  font-size: 13px;
  color: var(--stats-muted);
}
</style>
