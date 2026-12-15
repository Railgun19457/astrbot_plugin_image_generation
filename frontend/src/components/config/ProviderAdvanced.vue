<template>
  <section class="stat-card panel-card">
    <h3 class="section-title mb-3">模型与调度</h3>
    <v-expansion-panels variant="accordion">
      <v-expansion-panel title="单模型配置 · 别名、快捷指令与能力">
        <v-expansion-panel-text>
          <p class="section-subtitle mb-4">
            先添加可用模型。未配置时继承供应商能力。快捷指令不带前缀，保存时检查标准命令冲突；正则及自定义插件请自行核对。
          </p>
          <v-select
            v-model="model"
            :items="form.available_models"
            label="模型 ID"
          />
          <template v-if="model">
            <p v-if="remote" class="mb-3">
              远端快照：{{ remote.name }} · {{ remote.description }}
              {{ remote.capabilities }}
            </p>
            <v-btn v-if="!row" variant="tonal" @click="create"
              >添加本地覆盖</v-btn
            >
            <div v-else class="advanced-grid">
              <v-text-field v-model="row.display_name" label="显示名称" />
              <v-text-field v-model="row.description" label="用途描述" />
              <v-combobox
                v-for="(label, k) in lists"
                :key="k"
                v-model="row[k]"
                :label="label"
                multiple
                chips
                closable-chips
              />
              <template v-if="['custom_http', 'openai'].includes(form.__template_key)">
                <v-select v-model="row.default_size" :items="row.sizes || []" clearable
                  label="默认像素尺寸" hint="未指定时采用原生尺寸列表首项" persistent-hint />
                <v-select v-model="row.size_policy" label="尺寸策略"
                  :placeholder="form.__template_key === 'custom_http' ? '自动匹配' : '严格校验'"
                  :items="[{title:'自动匹配',value:'nearest'},{title:'严格校验',value:'strict'},{title:'固定尺寸',value:'fixed'}]" />
              </template>
              <v-select
                v-model="row.references"
                clearable
                label="参考图（留空继承）"
                :items="['none', 'optional', 'required']"
                @click:clear="clearRef"
              />
              <v-text-field
                v-for="(label, k) in limits"
                :key="k"
                v-model.number="row[k]"
                type="number"
                min="0"
                :label="label"
              />
              <v-select
                v-for="(label, k) in flags"
                :key="k"
                :model-value="row[k] ?? 'default'"
                :label="label"
                :items="choices"
                @update:model-value="setFlag(k, $event)"
              />
              <v-textarea
                v-if="form.__template_key === 'custom_http'"
                label="扩展参数定义 JSON"
                :model-value="parameterText"
                @update:model-value="setParameters"
                placeholder='{"seed":{"type":"int","default":1,"min":0}}'
                :error-messages="parameterError"
                rows="3"
              />
              <v-btn variant="text" @click="remove">撤销此模型覆盖</v-btn>
            </div>
          </template>
        </v-expansion-panel-text>
      </v-expansion-panel>
      <v-expansion-panel title="调度与重试">
        <v-expansion-panel-text>
          <div class="advanced-grid">
            <v-text-field
              v-model="form.schedule_group"
              label="调度分组（默认按供应商）"
            />
            <v-select
              v-model="form.retry_policy"
              :items="policies"
              label="重试策略"
            />
            <v-text-field
              v-for="(label, k) in schedule"
              :key="k"
              v-model.number="form[k]"
              :label="label"
              type="number"
              min="0"
            />
          </div>
        </v-expansion-panel-text>
      </v-expansion-panel>
      <v-expansion-panel title="模型发现 · 自定义映射">
        <v-expansion-panel-text>
          <v-switch
            v-model="form.track_availability"
            label="标记已发现后下架的模型（保留手工配置）"
            color="primary"
            hide-details
          />
          <p>
            留空使用内置拉取方式，填写后请在上方手动拉取。仅使用可信的模型列表接口。
          </p>
          <v-textarea
            v-model="form.discovery_json"
            label="发现请求 JSON"
            class="mt-3"
            placeholder='{"endpoint":"/v1/models","list_path":"data","id_path":"id"}'
          />
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
    <template v-if="form.__template_key === 'custom_http'">
      <v-select
        v-model="form.request_mode"
        class="mt-5"
        label="HTTP 请求模式"
        :items="['sync', 'async']"
      />
      <p class="section-subtitle mb-3">
        提交沿用下方适配器请求配置。阶段 JSON 仅填写覆盖项；密钥请使用 {api_key}
        占位符。
      </p>
      <v-expansion-panels variant="accordion">
        <v-expansion-panel v-for="(label, k) in stages" :key="k" :title="label">
          <v-expansion-panel-text>
            <v-textarea
              v-model="form[k]"
              rows="5"
              label="JSON 对象"
              variant="outlined"
            />
          </v-expansion-panel-text>
        </v-expansion-panel>
      </v-expansion-panels>
    </template>
  </section>
</template>

<script setup>
import { computed, ref, watch } from "vue";
const props = defineProps({ form: Object });
const model = ref("");
watch(
  () => props.form.available_models?.slice(),
  (ids) => {
    if (!ids?.includes(model.value)) model.value = ids?.[0] || "";
  },
  { immediate: true },
);
const row = computed(() =>
  Object.hasOwn(props.form.model_profiles || {}, model.value)
    ? props.form.model_profiles[model.value]
    : null,
);
const parameterText = computed(() =>
  typeof row.value?.parameters === "string"
    ? row.value.parameters
    : JSON.stringify(row.value?.parameters || {}, null, 2),
);
const parameterError = computed(() =>
  typeof row.value?.parameters === "string" ? "请填写合法 JSON 对象" : "",
);
function setParameters(text) {
  try {
    const value = JSON.parse(text || "{}");
    if (!value || Array.isArray(value) || typeof value !== "object")
      throw Error();
    row.value.parameters = value;
  } catch {
    row.value.parameters = text;
  }
}
const remote = computed(() =>
  props.form.model_cache?.find((m) => m.id === model.value),
);
function create() {
  props.form.model_profiles = {
    ...props.form.model_profiles,
    [model.value]: {},
  };
}
function remove() {
  delete props.form.model_profiles[model.value];
}
function clearRef() {
  delete row.value.references;
}
function setFlag(k, v) {
  if (v === "default") delete row.value[k];
  else row.value[k] = v;
}
const choices = [
  { title: "默认", value: "default" },
  { title: "是", value: true },
  { title: "否", value: false },
];
const lists = {
  aliases: "别名",
  shortcut_commands: "快捷指令",
  tags: "自动匹配标签",
  aspect_ratios: "宽高比",
  resolutions: "分辨率档位（如 1K、2K）",
  sizes: "原生尺寸（如 1024x1024）",
};
const limits = {
  priority: "自动优先级",
  min_refs: "最少参考图",
  max_refs: "最多参考图（0 不限）",
};
const flags = {
  enabled: "启用模型",
  selectable: "允许主动指定",
  auto_select: "参与自动选择",
  text_to_image: "支持文生图",
  edit: "支持编辑",
  gif: "支持 GIF",
};
const policies = [
  { title: "兼容原配置", value: "legacy" },
  { title: "继承全局", value: "inherit" },
  { title: "禁用重试", value: "disabled" },
  { title: "自定义", value: "custom" },
];
const schedule = computed(() => ({
  min_interval_ms: "最短提交间隔 (ms)",
  max_requests: "并发请求数（0 不限）",
  ...(props.form.request_mode === "async"
    ? {
        max_inflight: "远端在途数（0 不限）",
        task_timeout: "任务总超时（秒，默认 600）",
      }
    : {}),
  ...(props.form.retry_policy === "custom"
    ? { retry_count: "额外重试次数（0–20）", retry_backoff_ms: "退避基数 (ms)" }
    : {}),
}));
const stages = computed(() => ({
  submit_json: "提交覆盖 · 任务 ID 与业务判断",
  ...(props.form.request_mode === "async"
    ? {
        poll_json: "状态查询与映射",
        result_json: "独立结果接口（可选）",
        cancel_json: "远端取消（可选）",
      }
    : {}),
  edit_json: "携带参考图时的请求覆盖",
  download_headers_json: "同源下载请求头",
}));
</script>
<style scoped>
.advanced-grid {
  display: grid;
  gap: 10px;
  grid-template-columns: repeat(auto-fit, minmax(min(230px, 100%), 1fr));
  padding-top: 8px;
}
</style>
