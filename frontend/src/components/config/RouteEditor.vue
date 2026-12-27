<template>
  <section class="stat-card panel-card">
    <div class="card-head">
      <h2 class="section-title">自动路由</h2>
      <v-btn color="primary" variant="tonal" @click="adding = true"
        >新增路由</v-btn
      >
    </div>
    <div v-if="graph" class="cfg-grid">
      <FormField
        kind="select"
        label="当前编辑"
        :items="routes"
        v-model="current"
      />
      <FormField
        kind="select"
        label="自动 / auto 指向"
        :items="routes"
        v-model="routing.default_route"
      />
      <FormField
        kind="text-field"
        label="路由名称"
        v-model="graph.display_name"
      />
      <ModelSelector
        :options="options"
        label="兜底模型"
        placeholder="无匹配时返回错误"
        v-model="graph.fallback"
      />
    </div>
    <div v-else class="empty-state">添加一条路由，按请求条件选择模型</div>
    <div v-if="graph" class="d-flex align-center mt-3 ga-2 flex-wrap">
      <v-switch
        v-model="routing.show_route"
        label="指令显示选模结果"
        hide-details
      />
      <span v-if="links.length">{{ links.length }} 处引用</span>
      <DeleteButton
        label="删除路由"
        :confirm="
          links.length
            ? '请先解除引用：' + links.map((x) => x.label).join('、')
            : '删除路由 ' + current + '？'
        "
        @remove="remove"
      />
    </div>
  </section>
  <RouteCanvas
    v-if="graph"
    :key="current"
    :config="config"
    :route-id="current"
    :options="options"
    :graph="graph"
    @replace="routing.routes[current] = $event"
  />
  <v-dialog v-model="adding" max-width="450"
    ><v-card class="ig-dialog-card"
      ><v-card-title>新增自动路由</v-card-title>
      <v-card-text class="cfg-stack">
        <FormField
          kind="text-field"
          label="路由 ID"
          v-model="id"
          placeholder="例如 general"
          :error-messages="
            id && !ok ? '仅使用不重复的文字、数字、下划线或短横线' : ''
          "
        />
        <FormField kind="text-field" label="显示名称" v-model="name" />
        <FormField
          kind="select"
          label="起始模板"
          v-model="template"
          :items="
            Object.entries(templates).map(([value, title]) => ({
              value,
              title,
            }))
          "
        /> </v-card-text
      ><v-card-actions
        ><v-spacer /><v-btn @click="adding = false">取消</v-btn
        ><v-btn color="primary" :disabled="!ok" @click="add"
          >创建</v-btn
        ></v-card-actions
      ></v-card
    ></v-dialog
  >
</template>
<script setup>
import { ref, computed, watch } from "vue";
import { graphFor, templates } from "./routeGraph.mjs";
import { references, modelGroups } from "../../composables/modelCatalog.mjs";
import ModelSelector from "../common/ModelSelector.vue";
import DeleteButton from "../common/DeleteButton.vue";
import RouteCanvas from "./RouteCanvas.vue";
const props = defineProps({ config: Object, sessions: Array });
const routing = computed(() => props.config.model_routing);
const adding = ref(false),
  id = ref(""),
  name = ref(""),
  template = ref("has_refs"),
  current = ref("");
const routes = computed(() =>
  Object.entries(routing.value.routes).map(([value, r]) => ({
    value,
    title: r.display_name ? r.display_name + " · " + value : value,
  })),
);
watch(
  routes,
  (items) => {
    if (!items.some((i) => i.value === current.value))
      current.value = items[0]?.value || "";
  },
  { immediate: true },
);
const graph = computed(() =>
  Object.hasOwn(routing.value.routes, current.value)
    ? routing.value.routes[current.value]
    : null,
);
const ok = computed(
  () =>
    /^[\p{L}\d_-]{1,64}$/u.test(id.value) &&
    !(id.value in routing.value.routes) &&
    !routes.value.some((r) => r.value.toLowerCase() === id.value.toLowerCase()),
);
const options = computed(() =>
  modelGroups(props.config)
    .filter((g) => g.channels.some((c) => c.enabled))
    .map((g) => ({
      value: g.id,
      title: g.defaults.display_name || g.id,
      aliases: g.defaults.aliases,
    })),
);
const links = computed(() =>
  references(props.config, props.sessions).filter(
    (r) => r.value === "@route/" + current.value,
  ),
);
function add() {
  if (!ok.value) return;
  routing.value.routes[id.value] = graphFor(template.value, name.value);
  current.value = id.value;
  routing.value.default_route ||= id.value;
  adding.value = false;
  id.value = name.value = "";
}
function remove() {
  if (links.value.length) return;
  const key = current.value;
  delete routing.value.routes[key];
  current.value = Object.keys(routing.value.routes)[0] || "";
  if (routing.value.default_route === key)
    routing.value.default_route = current.value;
}
</script>
