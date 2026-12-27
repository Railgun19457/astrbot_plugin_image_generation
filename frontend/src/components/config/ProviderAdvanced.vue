<template>
  <section class="stat-card panel-card">
    <h3 class="section-title mb-3">连接与调度</h3>
    <div class="advanced-grid">
      <FormField
        kind="text-field"
        v-model="form.schedule_group"
        label="调度分组"
      />
      <FormField
        kind="select"
        v-model="form.retry_policy"
        :items="policies"
        label="重试策略"
      />
      <FormField
        kind="text-field"
        v-for="(label, k) in schedule"
        :key="k"
        v-model.number="form[k]"
        :label="label"
        type="number"
        min="0"
      />
    </div>
    <FormField
      kind="text-field"
      v-model="endpoint"
      label="模型列表端点"
      placeholder="使用协议默认地址"
      class="mt-4"
    />
  </section>
  <section
    class="stat-card panel-card"
    v-if="form.__template_key === 'custom_http'"
  >
    <h3 class="section-title">请求配置</h3>

    <FormField
      kind="select"
      v-model="form.request_mode"
      class="mt-5"
      label="HTTP 请求模式"
      :items="['sync', 'async']"
    />
    <p class="text-body-2 my-3">
      提交沿用下方适配器请求配置。阶段 JSON 仅填写覆盖项；密钥请使用 {api_key}
      占位符。
    </p>
    <FormField
      kind="textarea"
      v-for="(label, k) in stages"
      :key="k"
      :label="label"
      class="mt-4"
      v-model="form[k]"
      rows="5"
    />
  </section>
</template>

<script setup>
import { computed } from "vue";
const props = defineProps({ form: Object });
const endpoint = computed({
  get: () => JSON.parse(props.form.discovery_json || "{}").endpoint || "",
  set: (value) => {
    const spec = JSON.parse(props.form.discovery_json || "{}");
    props.form.discovery_json = value.trim()
      ? JSON.stringify({ ...spec, endpoint: value.trim() })
      : "";
  },
});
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
