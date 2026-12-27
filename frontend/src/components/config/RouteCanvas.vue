<template>
  <section class="stat-card graph" :class="{ expanded }">
    <div class="tools">
      <v-btn variant="tonal" color="primary" @click="library = !library"
        >节点库</v-btn
      >
      <v-btn :disabled="!past.length" @click="travel(past, future)"
        >画布撤销</v-btn
      >
      <v-btn :disabled="!future.length" @click="travel(future, past)"
        >重做</v-btn
      >
      <v-btn @click="arrange">自动布局</v-btn>
      <v-btn @click="fit">适应画布</v-btn>
      <v-btn :disabled="!selectedIds.length" @click="duplicate">复制</v-btn>
      <DeleteButton
        label="删除选中节点"
        :disabled="!selectedIds.length"
        confirm="删除选中节点和相关连线？"
        @remove="remove(selectedIds)"
      />
      <v-btn @click="expanded = !expanded">{{
        expanded ? "退出全屏" : "全屏"
      }}</v-btn>
      <v-btn color="primary" variant="tonal" @click="preview = !preview">{{
        preview ? "返回编辑" : "试算"
      }}</v-btn>
    </div>
    <div v-if="orphans.length" class="d-flex align-center px-3 flex-wrap">
      <v-btn
        v-for="n in orphans"
        :key="n.id"
        color="warning"
        variant="text"
        @click="focus(n)"
        >未连接 · {{ label(n) }}</v-btn
      >
      <DeleteButton
        label="清理未连接节点"
        confirm="清理所有从入口无法到达的节点？"
        @remove="remove(orphans.map((n) => n.id))"
      />
    </div>
    <div class="board" :class="{ library }">
      <aside v-if="library" class="palette">
        <FormField
          kind="text-field"
          label="搜索节点"
          density="compact"
          v-model="filter"
        />
        <button
          v-for="t in choices"
          :key="t"
          draggable="true"
          @dragstart="$event.dataTransfer.setData('text/plain', t)"
          @click="add(t)"
        >
          <span>＋</span>{{ types[t] }}
        </button>
      </aside>
      <div class="workspace" @drop.prevent="drop" @dragover.prevent>
        <VueFlow
          ref="flow"
          :nodes="nodes"
          :edges="edges"
          :min-zoom="0.15"
          :max-zoom="2"
          fit-view-on-init
          :delete-key-code="null"
          @connect="(e) => link(e.source, e.sourceHandle, e.target)"
          @node-click="choose($event.node.id)"
          @node-drag-stop="drag"
          @selection-drag-stop="drag"
          @edge-double-click="
            (e) => link(e.edge.source, e.edge.sourceHandle, null)
          "
          @nodes-change="selection"
        >
          <Background :gap="20" :size="1.4" />
          <template #node-rule="{ data }">
            <div
              class="rule"
              :class="{
                active: selected === data.n.id,
                visited: data.visited,
                terminal: !data.ports.length,
              }"
            >
              <Handle
                v-if="data.n.type !== 'start'"
                type="target"
                :position="Position.Left"
              />
              <strong>{{ label(data.n) }}</strong>
              <div v-if="!data.ports.length" class="summary">
                {{ summary(data.n) }}
              </div>
              <div
                v-for="(p, i) in data.ports"
                :key="p.id"
                class="out"
                :title="p.label"
              >
                {{ p.label
                }}<Handle
                  type="source"
                  :id="p.id"
                  :position="Position.Right"
                  :style="{ top: 59 + i * 34 + 'px' }"
                />
              </div>
            </div>
          </template>
        </VueFlow>
        <div class="guide">拖动端口连线 · 双击连线断开 · Shift 框选</div>
      </div>
      <aside class="detail">
        <RoutePreview
          v-if="preview"
          :config="config"
          :route-id="routeId"
          :graph="graph"
          @trace="trace = $event"
        />
        <RouteInspector
          v-else-if="active"
          :key="active.id"
          :graph="graph"
          :n="active"
          :options="options"
          :config="config"
          @link="link"
          @remove="remove([selected])"
        />
        <span v-else>选择节点编辑条件和连线</span>
      </aside>
    </div>
  </section>
</template>
<script setup>
import { computed, ref, watch, nextTick } from "vue";
import { VueFlow, Handle, Position } from "@vue-flow/core";
import { Background } from "@vue-flow/background";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import RouteInspector from "./RouteInspector.vue";
import RoutePreview from "./RoutePreview.vue";
import DeleteButton from "../common/DeleteButton.vue";
import { types, node, ports, layout, reachable, uid } from "./routeGraph.mjs";
const props = defineProps({
  graph: Object,
  routeId: String,
  options: Array,
  config: Object,
});
const emit = defineEmits(["replace"]);
const flow = ref(),
  preview = ref(false),
  expanded = ref(false),
  library = ref(true),
  filter = ref(""),
  trace = ref([]);
const selected = ref(props.graph.nodes[1]?.id || props.graph.nodes[0].id),
  multi = ref([]);
const choices = computed(() =>
  Object.keys(types).filter(
    (t) => t !== "start" && types[t].includes(filter.value),
  ),
);
const active = computed(() =>
  props.graph.nodes.find((n) => n.id === selected.value),
);
const selectedIds = computed(() =>
  props.graph.nodes
    .filter(
      (n) =>
        n.type !== "start" &&
        (multi.value.length > 1
          ? multi.value.includes(n.id)
          : selected.value === n.id),
    )
    .map((n) => n.id),
);
const orphans = computed(() => {
  const g = props.graph,
    seen = reachable(g, g.nodes.find((n) => n.type === "start").id);
  return g.nodes.filter((n) => !seen.has(n.id));
});
function label(n) {
  return props.graph.nodes.indexOf(n) + 1 + " · " + types[n.type];
}
function summary(n) {
  return n.type === "reject"
    ? n.settings.message || "拒绝请求"
    : n.settings.models
        .map((k) => props.options.find((o) => o.value === k)?.title || k)
        .join(" → ") || "请选择模型";
}
const nodes = computed(() =>
  props.graph.nodes.map((n,i) => ({
    id: n.id,
    type: "rule",
    position: { ...(props.graph.layout?.[n.id]||{x:i*265,y:0}) },
    data: {
      n,
      ports: ports(n),
      visited: trace.value.some((t) => t.id === n.id),
    },
  })),
);
const edges = computed(() =>
  props.graph.edges.map((e) => {
    const hit = trace.value.some((t) => t.id === e.source && t.port === e.port);
    return {
      id: e.source + "-" + e.port + "-" + e.target,
      source: e.source,
      target: e.target,
      sourceHandle: e.port,
      animated: hit,
      style: {
        stroke: hit ? "rgb(var(--v-theme-primary))" : "#94a3b8",
        strokeWidth: hit ? 3 : 2,
      },
    };
  }),
);
watch([expanded,library],()=>fit())
const past = ref([]),
  future = ref([]);
let restoring = "";
watch(
  () => JSON.stringify(props.graph),
  (newValue, old) => {
    trace.value = [];
    if (newValue !== restoring) {
      past.value.push(old);
      if (past.value.length > 60) past.value.shift();
      future.value = [];
    }
    restoring = "";
    nextTick(() => flow.value?.updateNodeInternals());
  },
);
function travel(from, to) {
  if (!from.length) return;
  to.push(JSON.stringify(props.graph));
  restoring = from.pop();
  emit("replace", JSON.parse(restoring));
}
function fit() {
  nextTick(() => flow.value?.fitView({ padding: 0.2, duration: 200 }));
}
function arrange() {
  props.graph.layout = layout(props.graph);
  fit();
}
function focus(n) {
  choose(n.id);
  flow.value?.fitView({ nodes: [n.id], maxZoom: 1, duration: 200 });
}
function choose(id) {
  selected.value = id;
  preview.value = false;
}
function selection(changes) {
  for (const e of changes)
    if (e.type === "select")
      multi.value = e.selected
        ? [...new Set([...multi.value, e.id])]
        : multi.value.filter((id) => id !== e.id);
}
function add(type, position) {
  if (!choices.value.includes(type)) return;
  props.graph.layout??=layout(props.graph)
  const n = node(type),
    g = props.graph;
  g.nodes.push(n);
  g.layout[n.id] = position || {
    x: g.nodes.length * 36,
    y: 180 + g.nodes.length * 36,
  };
  choose(n.id);
  if (!position) fit();
}
function drop(e) {
  add(
    e.dataTransfer.getData("text/plain"),
    flow.value.screenToFlowCoordinate({ x: e.clientX, y: e.clientY }),
  );
}
function drag({ nodes }) {
  props.graph.layout??=layout(props.graph)
  for (const n of nodes) props.graph.layout[n.id] = { ...n.position };
}
function remove(ids) {
  const g = props.graph;
  g.nodes = g.nodes.filter((n) => !ids.includes(n.id));
  g.edges = g.edges.filter(
    (e) => !ids.includes(e.source) && !ids.includes(e.target),
  );
  for (const id of ids) delete g.layout?.[id];
  selected.value = g.nodes[0].id;
  multi.value = [];
}
function duplicate() {
  props.graph.layout??=layout(props.graph)
  const g = props.graph,
    map = new Map(selectedIds.value.map((id) => [id, uid()]));
  for (const n of g.nodes.slice())
    if (map.has(n.id)) {
      const id = map.get(n.id),
        pos = g.layout[n.id];
      g.nodes.push({ ...JSON.parse(JSON.stringify(n)), id });
      g.layout[id] = { x: pos.x + 42, y: pos.y + 100 };
      choose(id);
    }
  for (const e of g.edges.slice())
    if (map.has(e.source) && map.has(e.target))
      g.edges.push({
        ...e,
        source: map.get(e.source),
        target: map.get(e.target),
      });
  fit();
}
function link(source, port, target) {
  const g = props.graph;
  if (target && reachable(g, target).has(source)) return;
  g.edges = g.edges.filter((e) => e.source !== source || e.port !== port);
  if (target) g.edges.push({ source, port, target });
}
</script>
<style scoped>
.graph {
  overflow: hidden;
  container-type: inline-size;
}
.board {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 295px;
  height: 620px;
  border-top: 1px solid var(--stats-border);
}
.board.library {
  grid-template-columns: 166px minmax(0, 1fr) 295px;
}
.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  padding: 12px;
  gap: 4px;
}
.tools :deep(.v-btn) {
  font-size: 13px;
  padding-inline: 10px;
  min-width: auto;
  box-shadow: none;
}
aside {
  overflow: auto;
  padding: 14px;
  min-width: 0;
}
.palette button {
  display: flex;
  align-items: center;
  gap: 5px;
  cursor: grab;
  padding: 8px 4px;
  border-radius: 7px;
  width: 100%;
  font-size: 14px;
}
.palette button:hover,
.out:hover {
  background: rgba(var(--v-theme-primary), 0.1);
}
.palette span {
  color: rgb(var(--v-theme-primary));
}
.workspace {
  position: relative;
  min-width: 0;
  min-height: 0;
  background: rgba(var(--v-theme-primary), 0.04);
}
.guide {
  position: absolute;
  bottom: 8px;
  left: 10px;
  font-size: 12px;
  pointer-events: none;
  color: rgba(var(--v-theme-on-surface), 0.7);
}
.rule {
  width: 208px;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
  border: 1px solid var(--stats-border);
  border-radius: 12px;
  box-shadow: 0 3px 12px #15204012;
  padding-bottom: 6px;
}
.rule strong {
  display: block;
  border-radius: 11px 11px 0 0;
  padding: 10px 14px;
  height: 42px;
  background: rgba(var(--v-theme-primary), 0.1);
}
.terminal strong {
  background: rgba(var(--v-theme-success), 0.12);
}
.active,
.visited,
:deep(.selected) .rule {
  outline: 2px solid rgb(var(--v-theme-primary));
}
.out,
.summary {
  padding: 6px 14px;
  font-size: 14px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  height: 34px;
}
.out {
  text-align: right;
}
.rule :deep(.vue-flow__handle) {
  background: rgb(var(--v-theme-primary));
  width: 13px;
  height: 13px;
  border: 2px solid rgb(var(--v-theme-surface));
}
.detail :deep(.panel-card) {
  padding: 0;
  box-shadow: none;
  border: 0;
}
@container (max-width:980px) {
  .board,
  .board.library {
    grid-template-columns: minmax(0, 1fr) 265px;
    grid-template-rows: auto minmax(0, 1fr);
  }
  .palette {
    display: flex;
    grid-column: 1/-1;
    align-items: center;
    gap: 6px;
    padding: 6px;
  }
  .palette > * {
    min-width: 130px;
  }
  .palette button {
    white-space: nowrap;
  }
  .workspace,
  .detail {
    grid-row: 2;
  }
}
@container (max-width:680px) {
  .board,
  .board.library {
    display: flex;
    flex-direction: column;
    height: auto;
  }
  .workspace {
    height: 380px;
    flex-shrink: 0;
  }
  .detail {
    min-height: 180px;
  }
  .palette {
    flex-shrink: 0;
  }
}
</style>
<style>
.config-main:has(.graph.expanded) {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgb(var(--v-theme-surface));
  padding: 8px;
  overflow: auto;
}
.config-main:has(.graph.expanded) .cfg-stack:has(> .expanded) > :not(.expanded),
.config-main:has(.graph.expanded) .v-tabs {
  display: none !important;
}
.graph.expanded .board {
  min-height: calc(100dvh - 165px);
}
</style>
