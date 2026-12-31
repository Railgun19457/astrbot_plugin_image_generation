<template>
  <section class="stat-card panel-card">
    <div class="card-head compact">
      <div>
        <h2 class="section-title">路由试算</h2>
      </div>
      <v-btn variant="tonal" color="primary" :loading="busy" @click="preview"
        >试算</v-btn
      >
    </div>
    <div class="cfg-grid">
      <FormField
        kind="text-field"
        v-model="query.prompt"
        variant="outlined"
        density="comfortable"
        label="示例提示词"
        hide-details
        @keyup.enter="preview"
      />
      <FormField
        kind="text-field"
        v-model.number="query.references"
        variant="outlined"
        density="comfortable"
        label="参考图数量"
        type="number"
        min="0"
        hide-details
      />
      <FormField
        kind="select"
        v-model="query.ratio"
        :items="ASPECT_RATIOS"
        label="宽高比"
        variant="outlined"
        density="comfortable"
        hide-details
      />
      <FormField
        kind="select"
        v-model="query.resolution"
        :items="RESOLUTIONS"
        label="分辨率"
        variant="outlined"
        density="comfortable"
        hide-details
      />
      <FormField
        kind="text-field"
        label="张数"
        type="number"
        min="1"
        v-model.number="query.count"
      />
      <FormField kind="text-field" label="像素尺寸" v-model="query.pixels" />
      <FormField
        v-if="graph.nodes.some((n) => n.settings?.merged)"
        kind="textarea"
        rows="2"
        label="合并后的提示词"
        v-model="query.merged"
      />
      <template v-for="key in extras" :key="key">
        <FormField
          v-if="['presets', 'personas'].includes(key)"
          kind="combobox"
          multiple
          chips
          :label="types[key]"
          v-model="query[key]"
        />
        <FormField
          v-else
          kind="text-field"
          :label="types[key]"
          v-model="query[key]"
        />
      </template>
    </div>
    <div class="d-flex flex-wrap ga-4">
      <v-switch
        v-model="query.edit"
        color="primary"
        inset
        label="严格编辑"
        hide-details
      />
      <FormField
        kind="text-field"
        v-model="query.negative_prompt"
        label="负面提示词"
      />
      <v-switch
        v-model="query.gif"
        color="primary"
        inset
        label="GIF"
        hide-details
      />
    </div>
    <details>
      <summary>生成参数</summary>
      <FormField
        kind="textarea"
        rows="2"
        label="参数（JSON 对象）"
        v-model="parameterText"
        placeholder='{"steps": 20}'
      />
    </details>
    <v-alert v-if="error" type="error" variant="tonal">{{ error }}</v-alert>
    <div v-if="rows" class="result">
      <strong>{{
        rows.error || (rows.fallback ? "兜底 · " : "选中 · ") + rows.model
      }}</strong>
      <p v-for="(step, i) in rows.trace" :key="step.id">
        {{ i + 1 }}. {{ types[step.type] }}
        {{
          ports(graph.nodes.find((n) => n.id === step.id)).find(
            (p) => p.id === step.port,
          )?.label
        }}
      </p>
      <p v-for="(r, i) in rows.skipped" :key="i">
        {{ r.model }} · {{ r.reason }}
      </p>
      <p v-if="rows.alternatives.length">
        预计回退 · {{ rows.alternatives.join(" → ") }}
      </p>
    </div>
  </section>
</template>
<script setup>
import { ports, types } from "./routeGraph.mjs";
import { computed, reactive, ref, watch } from "vue";
import { apiPost } from "../../api";
import { ASPECT_RATIOS, RESOLUTIONS } from "../../utils";
const props = defineProps({ config: Object, routeId: String, graph: Object });
const emit = defineEmits(["trace"]);
const extras = computed(() =>
  ["source", "session_type", "session", "user", "presets", "personas"].filter(
    (t) => props.graph.nodes.some((n) => n.type === t),
  ),
);

const query = reactive({
  count: 1,
  pixels: "",
  merged: "",
  presets: [],
  personas: [],
  source: "指令",
  session_type: "私聊",
  prompt: "",
  references: 0,
  ratio: "不指定",
  resolution: "不指定",
  edit: false,
  negative_prompt: "",
  gif: false,
});
const parameterText = ref("");
const rows = ref(null);
watch(rows, (r) => emit("trace", r?.trace || []));
const error = ref("");
const busy = ref(false);
let revision = 0;
watch(
  [query, parameterText, () => props.config],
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
    const parameters = JSON.parse(parameterText.value.trim() || "{}");
    if (
      !parameters ||
      typeof parameters !== "object" ||
      Array.isArray(parameters)
    )
      throw new Error("生成参数必须是 JSON 对象");
    const data = await apiPost("page/routing/preview", {
      providers: props.config.providers,
      models: props.config.models,
      routing: props.config.routing,
      failover: props.config.failover,
      query: {
        ...query,
        parameters,
        count: Math.max(1, Number.parseInt(String(query.count ?? 1), 10) || 1),
        references: Math.max(
          0,
          Number.parseInt(String(query.references ?? 0), 10) || 0,
        ),
        route: props.routeId,
        default_ratio: props.config.generation.default_aspect_ratio,
        default_resolution: props.config.generation.default_resolution,
        merged: query.merged || query.prompt,
        pixels: String(query.pixels || "")
          .trim()
          .replace(/[X*×]/g, "x"),
      },
    });
    if (version === revision) rows.value = data.rows;
  } catch (e) {
    if (version === revision) error.value = e.message;
  } finally {
    if (version === revision) busy.value = false;
  }
}
</script>
<style scoped>
.cfg-grid {
  grid-template-columns: 1fr;
}
.result {
  overflow-wrap: anywhere;
  line-height: 1.9;
}
</style>
