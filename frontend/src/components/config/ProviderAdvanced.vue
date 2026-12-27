<template>
  <section class="stat-card panel-card">
    <h3 class="section-title mb-3">连接与调度</h3>
    <div class="advanced-grid">
      <ConfigField
        v-for="item in schedule"
        :key="item.key"
        :label="item.label"
        :description="item.desc"
      >
        <FormField
          kind="text-field"
          v-model.number="form[item.key]"
          :placeholder="item.placeholder"
          type="number"
          min="0"
          hide-details
        />
      </ConfigField>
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
import ConfigField from "./ConfigField.vue";

const props = defineProps({ form: Object });
function parseDiscovery(raw) {
  try {
    const parsed = JSON.parse(raw || "{}");
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? parsed
      : {};
  } catch {
    return {};
  }
}

const endpoint = computed({
  get: () => parseDiscovery(props.form.discovery_json).endpoint || "",
  set: (value) => {
    const spec = parseDiscovery(props.form.discovery_json);
    const trimmed = String(value || "").trim();
    if (trimmed) {
      spec.endpoint = trimmed;
    } else {
      delete spec.endpoint;
    }
    props.form.discovery_json = Object.keys(spec).length
      ? JSON.stringify(spec)
      : "";
  },
});

const schedule = computed(() => [
  {
    key: "min_interval_ms",
    label: "最短提交间隔（毫秒）",
    desc: "同一供应商两次请求之间的最小间隔，0 表示不限。",
    placeholder: "0 表示不限",
  },
  {
    key: "max_requests",
    label: "并发请求数",
    desc: "同一供应商允许同时进行的 HTTP 请求数，0 表示不限。",
    placeholder: "0 表示不限",
  },
  {
    key: "retry_backoff_ms",
    label: "重试间隔覆盖（毫秒）",
    desc: "覆盖全局原地重试间隔；填 0 或留空表示继承全局设置。",
    placeholder: "0 表示继承全局",
  },
  ...(props.form.request_mode === "async"
    ? [
        {
          key: "max_inflight",
          label: "远端在途数",
          desc: "异步模式下允许同时在远端排队/生成的任务上限，0 表示不限。",
          placeholder: "0 表示不限",
        },
        {
          key: "task_timeout",
          label: "任务总超时（秒）",
          desc: "异步任务轮询总超时时间，留空或填 0 默认 600 秒。",
          placeholder: "默认 600",
        },
      ]
    : []),
]);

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
  gap: 14px;
  grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr));
  padding-top: 4px;
}
</style>
