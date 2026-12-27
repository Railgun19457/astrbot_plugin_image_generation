<template>
  <div class="inspector">
    <div class="d-flex align-center">
      <strong>{{ types[n.type] }}</strong
      ><v-spacer /><DeleteButton
        v-if="n.type !== 'start'"
        label="删除节点"
        :confirm="connected ? '将同时断开相关连线' : ''"
        @remove="$emit('remove')"
      />
    </div>
    <OrderedModels
      v-if="n.type === 'model'"
      :options="options"
      v-model="s.models"
      label="按顺序添加候选"
    />
    <FormField
      v-if="n.type === 'reject'"
      kind="textarea"
      rows="3"
      label="返回提示"
      v-model="s.message"
    />
    <ModelSelector
      v-if="n.type === 'available'"
      :options="options"
      v-model="s.model"
    />
    <template v-if="n.type === 'keyword'">
      <v-switch v-model="s.merged" label="匹配合并后的提示词" hide-details />
      <v-switch v-model="s.ignore_case" label="忽略大小写" hide-details />
    </template>
    <div v-for="(p, i) in ports(n)" :key="p.id" class="branch">
      <template v-if="s.branches?.[i]">
        <div class="d-flex align-center">
          <strong>分支 {{ i + 1 }}</strong
          ><v-spacer />
          <v-btn size="small" variant="text" :disabled="!i" @click="move(i, -1)"
            >上移</v-btn
          >
          <v-btn
            size="small"
            variant="text"
            :disabled="i === s.branches.length - 1"
            @click="move(i, 1)"
            >下移</v-btn
          >
          <DeleteButton
            label="删除分支"
            :confirm="target(p.id) ? '同时断开此分支的连线？' : ''"
            @remove="drop(i, p.id)"
          />
        </div>
        <FormField
          v-if="n.type === 'weight'"
          kind="text-field"
          :label="'权重 · ' + p.label"
          type="number"
          min="0"
          v-model.number="s.branches[i].weight"
        />
        <template v-else-if="numeric.includes(n.type)">
          <FormField
            kind="select"
            label="条件"
            :items="items(operations)"
            v-model="s.branches[i].op"
          />
          <FormField
            kind="text-field"
            label="数量"
            type="number"
            min="0"
            v-model.number="s.branches[i].value"
          />
          <FormField
            v-if="s.branches[i].op === 'range'"
            kind="text-field"
            label="上限"
            type="number"
            min="0"
            v-model.number="s.branches[i].max"
          />
        </template>
        <template v-else>
          <FormField
            kind="select"
            label="匹配方式"
            :items="items({ any: '任一', all: '全部', none: '不包含' })"
            v-model="s.branches[i].mode"
          />
          <FormField
            kind="combobox"
            :label="n.type === 'keyword' ? '关键词' : '匹配值'"
            multiple
            chips
            closable-chips
            :items="suggestions[n.type] || []"
            v-model="s.branches[i].values"
          />
        </template>
      </template>
      <FormField
        kind="select"
        :label="s.branches?.[i] ? '转到' : p.label + ' →'"
        :model-value="target(p.id)"
        :items="targets"
        clearable
        placeholder="使用兜底"
        @update:model-value="$emit('link', n.id, p.id, $event)"
      />
    </div>
    <v-btn
      v-if="s.branches"
      variant="tonal"
      color="primary"
      @click="s.branches.push(branch(n.type))"
      >添加分支</v-btn
    >
  </div>
</template>
<script setup>
import { computed } from "vue";
import {
  ports,
  types,
  operations,
  numeric,
  branch,
  reachable,
} from "./routeGraph.mjs";
import DeleteButton from "../common/DeleteButton.vue";
import ModelSelector from "../common/ModelSelector.vue";
import OrderedModels from "./OrderedModels.vue";
const props = defineProps({
  n: Object,
  graph: Object,
  options: Array,
  config: Object,
});
const emit = defineEmits(["link", "remove"]);
const s = computed(() => props.n.settings || {});
const suggestions = computed(() => ({
  source: ["指令", "LLM", "API", "WebUI"],
  session_type: ["群聊", "私聊"],
  ratio: ["不指定", "1:1", "16:9", "9:16"],
  resolution: ["不指定", "1K", "2K", "4K"],
  pixels: ["不指定"],
  presets: props.config.prompt_templates.preset_templates.map(
    (p) => p.preset_name,
  ),
  personas: props.config.prompt_templates.personas.map((p) => p.persona_name),
}));
const items = (obj) =>
  Object.entries(obj).map(([value, title]) => ({ value, title }));
const connected = computed(() =>
  props.graph.edges.some((e) => [e.source, e.target].includes(props.n.id)),
);
const targets = computed(() =>
  props.graph.nodes.map((n, i) => ({
    value: n.id,
    title: i + 1 + " · " + types[n.type],
    props: {
      disabled:
        n.type === "start" || reachable(props.graph, n.id).has(props.n.id),
    },
  })),
);
const target = (port) =>
  props.graph.edges.find((e) => e.source === props.n.id && e.port === port)
    ?.target;
function move(i, by) {
  const a = s.value.branches;
  a.splice(i + by, 0, ...a.splice(i, 1));
}
function drop(i, port) {
  emit("link", props.n.id, port, null);
  s.value.branches.splice(i, 1);
}
</script>
<style scoped>
.inspector,
.branch {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.branch {
  border-top: 1px solid var(--stats-border);
  padding-top: 12px;
}
</style>
