<template>
  <section class="stat-card panel-card">
    <h3 class="section-title mb-4">各供应商实际能力</h3>
    <v-alert v-if="error" type="error" variant="tonal">{{ error }}</v-alert>
    <v-progress-linear v-else-if="!channels" indeterminate />
    <v-table v-else density="comfortable">
      <thead>
        <tr>
          <th>配置项</th>
          <th v-for="row in channels" :key="row.model">{{ row.model }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(label, k) in labels" :key="k">
          <th :class="{ 'text-primary': differs(k) }">{{ label }}</th>
          <td v-for="row in channels" :key="row.model">
            {{ display(row, k) }}
            <small class="d-block text-medium-emphasis">{{
              row.capability_sources[k]
            }}</small>
          </td>
        </tr>
      </tbody>
    </v-table>
  </section>
</template>
<script setup>
import { onMounted, ref } from "vue";
import { apiPost } from "../../api";
const props = defineProps({ model: String, providers: Array, models: Object });

const channels = ref(null);
const error = ref("");
const labels = {
  enabled: "启用",
  text_to_image: "文生图",
  references: "参考图",
  resolutions: "分辨率",
  aspect_ratios: "宽高比",
  min_refs: "最少参考图",
  max_refs: "参考图上限",
  edit: "严格编辑",
  gif: "GIF",
  sizes: "原生尺寸",
  auto_select: "参与自动选择",
  priority: "优先级",
};
function display(row, k) {
  const v = row[k];
  if (typeof v === "boolean") return v ? "是" : "否";
  if (k === "references")
    return { none: "不支持", optional: "可选", required: "必需" }[v];
  if (k === "max_refs" && !v) return row.references === "none" ? "—" : "不限";
  if (Array.isArray(v)) return v.join("、") || "—";
  return v;
}
function differs(k) {
  return new Set(channels.value.map((row) => display(row, k))).size > 1;
}
onMounted(async () => {
  try {
    channels.value = (
      await apiPost("page/routing/preview", {
        providers: props.providers,
        models: props.models,
        compare: props.model,
      })
    ).channels;
  } catch (e) {
    error.value = e.message;
  }
});
</script>
<style scoped>
th {
  white-space: nowrap;
}
td {
  min-width: 160px;
  overflow-wrap: anywhere;
}
</style>
