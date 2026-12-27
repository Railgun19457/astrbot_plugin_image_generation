<template>
  <section class="stat-card panel-card">
    <div class="card-head compact">
      <div>
        <h2 class="section-title">自动选模试算</h2>
        <p class="section-subtitle">
          按当前草稿检查能力与排序，不请求供应商，不消耗额度。实际调用仍需有效密钥。
        </p>
      </div>
      <v-btn variant="tonal" color="primary" :loading="busy" @click="preview"
        >试算</v-btn
      >
    </div>
    <div class="cfg-grid">
      <FormField kind="text-field"
        v-model="query.prompt"
        variant="outlined"
        density="comfortable"
        label="示例提示词"
        hide-details
        @keyup.enter="preview"
      />
      <FormField kind="text-field"
        v-model.number="query.references"
        variant="outlined"
        density="comfortable"
        label="参考图数量"
        type="number"
        min="0"
        hide-details
      />
      <FormField kind="select"
        v-model="query.ratio"
        :items="ASPECT_RATIOS"
        label="宽高比"
        variant="outlined"
        density="comfortable"
        hide-details
      />
      <FormField kind="select"
        v-model="query.resolution"
        :items="RESOLUTIONS"
        label="分辨率"
        variant="outlined"
        density="comfortable"
        hide-details
      />
    </div>
    <div class="d-flex flex-wrap ga-4">
      <v-switch
        v-model="query.edit"
        color="primary"
        label="严格编辑"
        hide-details
      />
      <v-switch v-model="query.gif" color="primary" label="GIF" hide-details />
    </div>
    <v-alert v-if="error" type="error" variant="tonal">{{ error }}</v-alert>
    <v-table v-if="rows?.length" density="comfortable">
      <thead>
        <tr>
          <th>模型</th>
          <th>试算结果</th>
          <th>匹配词</th>
          <th>优先级</th>
          <th>原生尺寸</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.model">
          <td>{{ row.model }}</td>
          <td>{{ row.reason || "候选 " + row.rank }}</td>
          <td>{{ row.matches?.join("、") || "—" }}</td>
          <td>{{ row.priority }}</td>
          <td>{{ row.size || "—" }}</td>
        </tr>
      </tbody>
    </v-table>
    <p v-else-if="rows" class="section-subtitle">请先在供应商中添加模型。</p>
  </section>
</template>
<script setup>
import { reactive, ref, watch } from "vue";
import { apiPost } from "../../api";
import { ASPECT_RATIOS, RESOLUTIONS } from "../../utils";
const props = defineProps({ config: Object });
const query = reactive({
  prompt: "",
  references: 0,
  ratio: "不指定",
  resolution: "不指定",
  edit: false,
  gif: false,
});
const rows = ref(null);
const error = ref("");
const busy = ref(false);
let revision = 0;
watch(
  [query, () => props.config],
  () => {
    revision++;
    rows.value = null;
    error.value = "";
  },
  { deep: true },
);
async function preview() {
  const version = ++revision;
  busy.value = true;
  error.value = "";
  try {
    const data = await apiPost("page/routing/preview", {
      providers: props.config.api_providers, models: props.config.models,
      routing: props.config.model_routing,
      query: { ...query, current: props.config.generation.model },
    });
    if (version === revision) rows.value = data.rows;
  } catch (e) {
    if (version === revision) error.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>
