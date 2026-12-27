<template>
  <section class="stat-card graph" :class="{ expanded }">
    <!-- Compact Top Toolbar -->
    <div class="tools">
      <v-menu
        v-model="addMenuOpen"
        :close-on-content-click="false"
        location="bottom start"
      >
        <template #activator="{ props: menuProps }">
          <v-btn
            v-bind="menuProps"
            color="primary"
            variant="flat"
            rounded="lg"
            prepend-icon="$plus"
          >
            添加节点
          </v-btn>
        </template>
        <div class="node-picker">
          <input
            v-model="filter"
            type="text"
            class="node-picker__search"
            placeholder="搜索节点..."
            autofocus
          />
          <div class="node-picker__list">
            <template v-if="filteredCore.length">
              <div class="node-picker__group">常用节点</div>
              <button
                v-for="t in filteredCore"
                :key="t"
                type="button"
                class="node-picker__item"
                @click="addFromToolbar(t)"
              >
                <span class="node-picker__dot" :class="roleClass(t)" />
                {{ types[t] }}
              </button>
            </template>
            <template v-if="filteredExtra.length">
              <div class="node-picker__group">条件与分流</div>
              <button
                v-for="t in filteredExtra"
                :key="t"
                type="button"
                class="node-picker__item"
                @click="addFromToolbar(t)"
              >
                <span class="node-picker__dot" :class="roleClass(t)" />
                {{ types[t] }}
              </button>
            </template>
            <div
              v-if="!filteredCore.length && !filteredExtra.length"
              class="node-picker__empty"
            >
              没有匹配的节点
            </div>
          </div>
        </div>
      </v-menu>

      <v-btn :disabled="!past.length" variant="text" @click="travel(past, future)"
        >画布撤销</v-btn
      >
      <v-btn :disabled="!future.length" variant="text" @click="travel(future, past)"
        >重做</v-btn
      >
      <v-btn variant="text" @click="arrange">自动布局</v-btn>
      <v-btn variant="text" @click="fit">适应画布</v-btn>
      <v-btn :disabled="!selectedIds.length" variant="text" @click="duplicate"
        >复制</v-btn
      >
      <DeleteButton
        label="删除选中"
        :disabled="!selectedIds.length"
        confirm="删除选中节点和相关连线？"
        @remove="remove(selectedIds)"
      />
      <v-spacer />
      <v-btn variant="tonal" @click="expanded = !expanded">{{
        expanded ? "退出全屏" : "全屏"
      }}</v-btn>
      <v-btn
        color="primary"
        :variant="preview ? 'flat' : 'tonal'"
        @click="preview = !preview"
      >
        {{ preview ? "关闭试算" : "路径试算" }}
      </v-btn>
    </div>

    <!-- Unreachable Orphan Nodes Strip -->
    <div v-if="orphans.length" class="orphan-strip">
      <v-btn
        v-for="n in orphans"
        :key="n.id"
        color="warning"
        size="small"
        variant="text"
        @click="focus(n)"
      >
        未连接 · {{ label(n) }}
      </v-btn>
      <DeleteButton
        label="清理未连接节点"
        confirm="清理所有从入口无法到达的节点？"
        @remove="remove(orphans.map((n) => n.id))"
      />
    </div>

    <!-- Full-Width Canvas Board -->
    <div class="board" @click="closeContextMenu">
      <div class="workspace">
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
          @pane-context-menu="openContextMenu"
          @pane-click="closeContextMenu"
          @nodes-change="selection"
        >
          <Background :gap="20" :size="1.4" />

          <template #node-rule="{ data }">
            <RouteNodeCard
              :node="data.n"
              :ports="data.ports"
              :title="label(data.n)"
              :options="options"
              :suggestions="suggestions"
              :active="selected === data.n.id"
              :visited="data.visited"
              @remove="(id) => remove([id])"
              @add-branch="addBranch"
              @move-branch="moveBranch"
              @drop-branch="dropBranch"
            />
          </template>
        </VueFlow>

        <!-- Suggestion Datalists -->
        <datalist
          v-for="(vals, key) in suggestions"
          :key="key"
          :id="`sug-${key}`"
        >
          <option v-for="v in vals" :key="v" :value="v" />
        </datalist>

        <!-- Canvas Right-Click Context Menu -->
        <div
          v-if="contextMenu.open"
          class="node-picker context-picker"
          :style="{
            left: contextMenu.x + 'px',
            top: contextMenu.y + 'px',
          }"
          @click.stop
        >
          <input
            v-model="filter"
            type="text"
            class="node-picker__search"
            placeholder="搜索并在此添加节点..."
            autofocus
          />
          <div class="node-picker__list">
            <template v-if="filteredCore.length">
              <div class="node-picker__group">常用节点</div>
              <button
                v-for="t in filteredCore"
                :key="t"
                type="button"
                class="node-picker__item"
                @click="addAtContext(t)"
              >
                <span class="node-picker__dot" :class="roleClass(t)" />
                {{ types[t] }}
              </button>
            </template>
            <template v-if="filteredExtra.length">
              <div class="node-picker__group">条件与分流</div>
              <button
                v-for="t in filteredExtra"
                :key="t"
                type="button"
                class="node-picker__item"
                @click="addAtContext(t)"
              >
                <span class="node-picker__dot" :class="roleClass(t)" />
                {{ types[t] }}
              </button>
            </template>
          </div>
        </div>

        <div class="guide">
          右键空白处添加节点 · 拖动右侧圆点连线 · 双击连线断开 · 节点内直接编辑
        </div>
      </div>

      <!-- Floating Slide-Over Trial Drawer -->
      <aside v-if="preview" class="preview-drawer" @click.stop>
        <div class="preview-drawer__head">
          <strong>路径试算</strong>
          <v-btn
            icon="$close"
            size="x-small"
            variant="text"
            @click="preview = false"
          />
        </div>
        <div class="preview-drawer__body">
          <RoutePreview
            :config="config"
            :route-id="routeId"
            :graph="graph"
            @trace="trace = $event"
          />
        </div>
      </aside>
    </div>
  </section>
</template>

<script setup>
import { computed, reactive, ref, watch, nextTick } from "vue";
import { VueFlow } from "@vue-flow/core";
import { Background } from "@vue-flow/background";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import RouteNodeCard from "./RouteNodeCard.vue";
import RoutePreview from "./RoutePreview.vue";
import DeleteButton from "../common/DeleteButton.vue";
import {
  types,
  CORE_NODES,
  EXTRA_NODES,
  node,
  branch,
  ports,
  layout,
  reachable,
  uid,
} from "./routeGraph.mjs";
import { deepClone } from "../../constants/options.mjs";
import { ASPECT_RATIOS, RESOLUTIONS } from "../../utils";

const props = defineProps({
  graph: Object,
  routeId: String,
  options: Array,
  config: Object,
});
const emit = defineEmits(["replace"]);

const flow = ref();
const preview = ref(false);
const expanded = ref(false);
const addMenuOpen = ref(false);
const filter = ref("");
const trace = ref([]);
const selected = ref(props.graph.nodes[1]?.id || props.graph.nodes[0]?.id);
const multi = ref([]);

const contextMenu = reactive({
  open: false,
  x: 0,
  y: 0,
  flowX: 0,
  flowY: 0,
});

const suggestions = computed(() => ({
  source: ["指令", "LLM", "API", "WebUI"],
  session_type: ["群聊", "私聊"],
  ratio: ASPECT_RATIOS,
  resolution: RESOLUTIONS,
  presets: props.config.prompt_templates.preset_templates.map(
    (p) => p.preset_name,
  ),
  personas: props.config.prompt_templates.personas.map((p) => p.persona_name),
}));

const filteredCore = computed(() =>
  CORE_NODES.filter((t) =>
    types[t].toLowerCase().includes(filter.value.trim().toLowerCase()),
  ),
);
const filteredExtra = computed(() =>
  EXTRA_NODES.filter((t) =>
    types[t].toLowerCase().includes(filter.value.trim().toLowerCase()),
  ),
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
  const g = props.graph;
  const startNode = g.nodes.find((n) => n.type === "start");
  if (!startNode) return [];
  const seen = reachable(g, startNode.id);
  return g.nodes.filter((n) => !seen.has(n.id));
});

function roleClass(t) {
  if (t === "start") return "role-start";
  if (t === "model") return "role-model";
  if (t === "reject") return "role-reject";
  if (t === "weight") return "role-split";
  return "role-judge";
}

function label(n) {
  return props.graph.nodes.indexOf(n) + 1 + " · " + types[n.type];
}

const nodes = computed(() =>
  props.graph.nodes.map((n, i) => ({
    id: n.id,
    type: "rule",
    position: { ...(props.graph.layout?.[n.id] || { x: i * 320, y: 0 }) },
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

watch(expanded, () => fit());

const past = ref([]);
const future = ref([]);
let restoring = "";
let externalReset = false;

watch(
  () => props.graph,
  (nextGraph, prevGraph) => {
    if (nextGraph !== prevGraph && restoring === "") {
      past.value = [];
      future.value = [];
      multi.value = [];
      externalReset = true;
    }
  },
);

watch(
  () => JSON.stringify(props.graph),
  (newValue, old) => {
    trace.value = [];
    if (externalReset) {
      externalReset = false;
    } else if (newValue !== restoring) {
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
  multi.value = [];
  emit("replace", JSON.parse(restoring));
}

function fit() {
  nextTick(() => flow.value?.fitView({ padding: 0.16, duration: 200 }));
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
  closeContextMenu();
}

function selection(changes) {
  for (const e of changes)
    if (e.type === "select")
      multi.value = e.selected
        ? [...new Set([...multi.value, e.id])]
        : multi.value.filter((id) => id !== e.id);
}

function add(type, position) {
  if (!types[type] || type === "start") return;
  props.graph.layout ??= layout(props.graph);
  const n = node(type);
  const g = props.graph;
  g.nodes.push(n);
  g.layout[n.id] = position || {
    x: 220 + (g.nodes.length % 5) * 48,
    y: 120 + (g.nodes.length % 5) * 44,
  };
  choose(n.id);
  if (!position) fit();
}

function addFromToolbar(type) {
  addMenuOpen.value = false;
  filter.value = "";
  add(type);
}

function openContextMenu(event) {
  event.preventDefault();
  const rect = event.currentTarget.getBoundingClientRect();
  const pos = flow.value.screenToFlowCoordinate({
    x: event.clientX,
    y: event.clientY,
  });
  contextMenu.x = Math.min(
    event.clientX - rect.left,
    Math.max(8, rect.width - 230),
  );
  contextMenu.y = Math.min(
    event.clientY - rect.top,
    Math.max(8, rect.height - 320),
  );
  contextMenu.flowX = pos.x;
  contextMenu.flowY = pos.y;
  filter.value = "";
  contextMenu.open = true;
}

function closeContextMenu() {
  contextMenu.open = false;
}

function addAtContext(type) {
  add(type, { x: contextMenu.flowX, y: contextMenu.flowY });
  closeContextMenu();
}

function drag({ nodes: dragged }) {
  props.graph.layout ??= layout(props.graph);
  for (const n of dragged) props.graph.layout[n.id] = { ...n.position };
}

function remove(ids) {
  const g = props.graph;
  g.nodes = g.nodes.filter((n) => !ids.includes(n.id));
  g.edges = g.edges.filter(
    (e) => !ids.includes(e.source) && !ids.includes(e.target),
  );
  for (const id of ids) delete g.layout?.[id];
  selected.value = g.nodes[0]?.id || "";
  multi.value = [];
}

function duplicate() {
  props.graph.layout ??= layout(props.graph);
  const g = props.graph;
  const map = new Map(selectedIds.value.map((id) => [id, uid()]));
  for (const n of g.nodes.slice()) {
    if (map.has(n.id)) {
      const id = map.get(n.id);
      const pos = g.layout[n.id] || { x: 100, y: 100 };
      g.nodes.push({ ...deepClone(n), id });
      g.layout[id] = { x: pos.x + 48, y: pos.y + 80 };
      choose(id);
    }
  }
  for (const e of g.edges.slice()) {
    if (map.has(e.source) && map.has(e.target)) {
      g.edges.push({
        ...e,
        source: map.get(e.source),
        target: map.get(e.target),
      });
    }
  }
  multi.value = [];
  fit();
}

function link(source, port, target) {
  const g = props.graph;
  if (target && reachable(g, target).has(source)) return;
  g.edges = g.edges.filter((e) => e.source !== source || e.port !== port);
  if (target) g.edges.push({ source, port, target });
}

function addBranch(n) {
  n.settings.branches.push(branch(n.type));
  nextTick(() => flow.value?.updateNodeInternals([n.id]));
}

function moveBranch(n, idx, delta) {
  const rows = n.settings.branches;
  const target = idx + delta;
  if (target < 0 || target >= rows.length) return;
  rows.splice(target, 0, ...rows.splice(idx, 1));
  nextTick(() => flow.value?.updateNodeInternals([n.id]));
}

function dropBranch(n, idx, portId) {
  if (n.settings.branches.length <= 1) return;
  n.settings.branches.splice(idx, 1);
  props.graph.edges = props.graph.edges.filter(
    (e) => e.source !== n.id || e.port !== portId,
  );
  nextTick(() => flow.value?.updateNodeInternals([n.id]));
}
</script>

<style scoped>
.graph {
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  padding: 10px 14px;
  gap: 6px;
}

.tools :deep(.v-btn) {
  font-size: 13px;
  min-width: auto;
  box-shadow: none;
}

.orphan-strip {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 4px 14px 8px;
  border-top: 1px solid var(--stats-border);
}

.board {
  position: relative;
  height: max(620px, calc(100dvh - 320px));
  border-top: 1px solid var(--stats-border);
}

.workspace {
  position: relative;
  width: 100%;
  height: 100%;
  background: rgba(var(--v-theme-primary), 0.03);
}

.workspace :deep(.vue-flow__node.selected) .cf-node {
  outline: 2px solid rgb(var(--v-theme-primary));
}

.guide {
  position: absolute;
  bottom: 10px;
  left: 12px;
  font-size: 12px;
  pointer-events: none;
  padding: 3px 8px;
  border-radius: 6px;
  background: rgba(var(--v-theme-surface), 0.78);
  color: rgba(var(--v-theme-on-surface), 0.72);
}

.node-picker {
  width: 224px;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
  border: 1px solid var(--stats-border);
  border-radius: 12px;
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.16);
  padding: 8px;
}

.context-picker {
  position: absolute;
  z-index: 30;
}

.node-picker__search {
  width: 100%;
  padding: 7px 10px;
  border-radius: 8px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  color: inherit;
  font-size: 13px;
  outline: none;
  margin-bottom: 6px;
}

.node-picker__search:focus {
  border-color: rgb(var(--v-theme-primary));
}

.node-picker__list {
  max-height: 290px;
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.node-picker__group {
  font-size: 11px;
  font-weight: 700;
  color: var(--stats-muted);
  padding: 6px 8px 3px;
}

.node-picker__item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  text-align: left;
  padding: 7px 8px;
  border-radius: 7px;
  font-size: 13.5px;
  cursor: pointer;
}

.node-picker__item:hover {
  background: rgba(var(--v-theme-primary), 0.1);
}

.node-picker__dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  flex-shrink: 0;
  background: rgb(var(--v-theme-primary));
}

.node-picker__dot.role-model {
  background: rgb(var(--v-theme-success));
}

.node-picker__dot.role-reject {
  background: rgb(var(--v-theme-error));
}

.node-picker__dot.role-split {
  background: rgb(var(--v-theme-warning));
}

.node-picker__empty {
  padding: 14px 8px;
  text-align: center;
  font-size: 13px;
  color: var(--stats-muted);
}

.preview-drawer {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  width: min(350px, 100%);
  z-index: 25;
  background: rgb(var(--v-theme-surface));
  border-left: 1px solid var(--stats-border);
  box-shadow: -8px 0 24px rgba(15, 23, 42, 0.12);
  display: flex;
  flex-direction: column;
}

.preview-drawer__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-bottom: 1px solid var(--stats-border);
}

.preview-drawer__body {
  flex: 1;
  overflow: auto;
  padding: 14px;
}

.preview-drawer__body :deep(.panel-card) {
  padding: 0;
  box-shadow: none;
  border: 0;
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
  height: calc(100dvh - 86px);
}
</style>
