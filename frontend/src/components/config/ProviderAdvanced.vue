<template>
  <section class="stat-card panel-card">
    <h3 class="section-title mb-3">连接与调度</h3>
    <v-expansion-panels variant="accordion">
      <v-expansion-panel title="调度与重试">
        <v-expansion-panel-text>
          <div class="advanced-grid">
            <FormField kind="text-field"
              v-model="form.schedule_group"
              label="调度分组（默认按供应商）"
            />
            <FormField kind="select"
              v-model="form.retry_policy"
              :items="policies"
              label="重试策略"
            />
            <FormField kind="text-field"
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
          <FormField kind="textarea"
            v-model="form.discovery_json"
            label="发现请求 JSON"
            class="mt-3"
            placeholder='{"endpoint":"/v1/models","list_path":"data","id_path":"id"}'
          />
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
    <template v-if="form.__template_key === 'custom_http'">
      <FormField kind="select"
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
            <FormField kind="textarea"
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
import { computed } from "vue";
const props = defineProps({ form: Object });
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
