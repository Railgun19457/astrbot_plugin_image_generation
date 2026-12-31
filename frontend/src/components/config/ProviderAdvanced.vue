<template>
  <section class="stat-card panel-card">
    <h3 class="section-title mb-3">连接与调度</h3>
    <p v-if="!policy.retry" class="mb-2">
      该协议限制每张图只提交一次，禁止自动重试。
    </p>
    <div class="advanced-grid">
      <v-switch
        v-for="(title, key) in permissions"
        :key="key"
        :label="title"
        hide-details
        :disabled="!policy[key]"
        :model-value="policy[key] && form.execution?.[key] !== false"
        @update:model-value="setPermission(key, $event)"
      />
    </div>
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
</template>

<script setup>
import { computed } from "vue";
import ConfigField from "./ConfigField.vue";

const props = defineProps({ form: Object, policy: Object });
const permissions = {
  retry: "原地重试",
  cross_channel: "跨渠道重试",
  fallback: "备用模型回退",
  target: "作为回退目标",
  resume: "重载后重新提交",
};
function setPermission(key, enabled) {
  const next = { ...props.form.execution };
  if (enabled) delete next[key];
  else next[key] = false;
  if (Object.keys(next).length) props.form.execution = next;
  else delete props.form.execution;
}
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

const schedule = computed(() =>
  [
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
  ].filter((item) => item.key !== "retry_backoff_ms" || props.policy.retry),
);
</script>
<style scoped>
.advanced-grid {
  display: grid;
  gap: 14px;
  grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr));
  padding-top: 4px;
}
</style>
