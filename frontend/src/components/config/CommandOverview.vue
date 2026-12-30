<template>
  <section class="stat-card panel-card">
    <h2 class="section-title">自动快捷指令</h2>
    <p class="section-subtitle">开启后自动跟随名称。可在模板或模型编辑页设置指令别名或排除单项。手动指令优先，重名自动跳过。</p>
    <div class="d-flex flex-wrap ga-4 mb-4">
      <v-switch v-for="(label, key) in { presets: '预设', personas: '人设', models: '模型' }"
        :key="key" v-model="config.auto_shortcuts[key]" :label="label"
        class="flex-grow-0" color="primary" density="compact" hide-details />
    </div>
    <AutomaticCommandList :config="config" />
    <div class="card-head">
      <h2 class="section-title">手动快捷指令</h2>
      <v-btn
        color="primary"
        variant="flat"
        rounded="lg"
        prepend-icon="$plus"
        @click="add"
        >新增指令</v-btn
      >
    </div>
    <FormField
      kind="text-field"
      v-if="config.shortcuts.length > 3"
      v-model="query"
      label="搜索指令、别名、说明"
      clearable
      class="mb-4"
      hide-details
    />
    <p v-if="!visible.length" class="empty-state">
      {{ config.shortcuts.length ? "没有匹配的指令" : "尚未添加快捷指令" }}
    </p>
    <v-defaults-provider :defaults="inputs">
      <div
        v-for="{ row, i } in visible"
        :key="identity(row)"
        class="d-flex align-center border-b py-3 ga-3"
      >
        <button class="command-row" @click="opened = [identity(row)]">
          <strong>{{
            row.aliases.map((a) => "/" + a).join("、") || "新指令"
          }}</strong>
          <span>{{ row.target }}</span
          ><span class="text-medium-emphasis">{{
            (row.parameters?.model && modelLabel(config, row.parameters.model)) ||
            row.description ||
            "—"
          }}</span>
        </button>
        <v-switch
          v-model="row.enabled"
          color="primary"
          inset
          aria-label="启用指令"
          hide-details
          class="flex-grow-0"
        />
        <v-btn variant="text" color="primary" @click="opened = [identity(row)]"
          >编辑</v-btn
        >
        <v-dialog
          :model-value="opened.includes(identity(row))"
          max-width="760"
          scrollable
          @update:model-value="opened = []"
        >
          <v-card class="ig-dialog-card"
            ><v-card-title class="d-flex align-center">编辑快捷指令<v-spacer/><v-switch class="flex-grow-0"
                  v-model="row.enabled"
                  label="启用"
                  color="primary"
                  inset
                  hide-details
                /></v-card-title
            ><v-card-text>
              <div class="shortcut-preview mb-4">
                <span class="shortcut-preview__label">指令效果预览</span>
                <code>{{ previewCommand(row) }}</code>
              </div>
              <h3 class="mb-3">基本信息</h3>
              <div class="cfg-grid">
                <FormField
                  kind="combobox"
                  v-model="row.aliases"
                  :autofocus="!row.aliases.length"
                  label="指令别名"
                  placeholder="输入别名后回车（不带 /）"
                  multiple
                  chips
                  closable-chips
                />
                <FormField
                  kind="select"
                  v-model="row.target"
                  label="目标指令"
                  :items="targets"
                  @update:model-value="reset(row)"
                />
                <FormField
                  kind="text-field"
                  style="grid-column:1/-1" v-model="row.description"
                  label="说明"
                />
                
              </div>
              <template v-if="row.target === '生图'">
                <h3 class="my-4">生图参数</h3>
                <div class="cfg-grid">
                  <ModelSelector
                    v-model="row.parameters.model"
                    :config="config"
                  />
                  <FormField
                    kind="text-field"
                    v-model.number="row.parameters.count"
                    label="数量"
                    type="number"
                    min="1"
                  />
                  <FormField
                    kind="text-field"
                    v-model="row.parameters.ratio"
                    label="比例"
                    placeholder="16:9"
                  />
                  <FormField
                    kind="select"
                    v-model="row.parameters.resolution"
                    label="分辨率"
                    :items="resolutionChoices"
                    clearable
                  />
                  <FormField
                    kind="text-field"
                    v-model="row.parameters.pixels"
                    label="像素尺寸"
                    placeholder="1216x832（与比例/分辨率互斥）"
                  />
                </div>
                <h3 class="my-4">提示词</h3>
                <div class="cfg-grid">
                  <FormField
                    kind="select"
                    v-model="row.parameters.presets"
                    label="预设"
                    :items="presets"
                    multiple
                    chips
                  />
                  <FormField
                    kind="select"
                    v-model="row.parameters.personas"
                    label="人设"
                    :items="personas"
                    multiple
                    chips
                  />
                </div>
                <FormField
                  kind="textarea"
                  class="mt-4"
                  v-model="row.parameters.prompt"
                  label="前置提示词"
                  rows="2" />
                <h3 class="my-4">生成选项</h3>
                <div class="cfg-grid">
                  <v-switch
                    v-model="row.parameters.edit"
                    color="primary"
                    inset
                    label="编辑"
                    hide-details
                  />
                  <v-switch
                    v-model="row.parameters.gif"
                    color="primary"
                    inset
                    label="GIF"
                    hide-details
                  /></div
              ></template>
              <FormField
                kind="text-field"
                v-else
                v-model="row.args"
                label="默认子命令和参数"
              /> </v-card-text
            ><v-card-actions
              ><v-btn variant="text" @click="undo(row, i)">撤销本次编辑</v-btn>
              <DeleteButton
                label="删除快捷指令"
                confirm="从草稿移除此快捷指令及全部别名？"
                @remove="
                  opened = [];
                  config.shortcuts.splice(i, 1);
                "
              />
              <v-spacer /><v-btn color="primary" @click="opened = []"
                >完成</v-btn
              ></v-card-actions
            ></v-card
          ></v-dialog
        >
      </div>
    </v-defaults-provider>
  </section>
</template>
<script setup>
import AutomaticCommandList from "./AutomaticCommandList.vue";
import { RESOLUTIONS } from "../../utils";
import { UNSPECIFIED } from "../../constants/options.mjs";
import DeleteButton from "../common/DeleteButton.vue";
import { shortcutDraft } from "./commands.mjs";
import ModelSelector from "../common/ModelSelector.vue";
import { modelLabel } from "../../composables/modelCatalog.mjs";
import { computed, ref, watch } from "vue";
const props = defineProps({ config: { type: Object, required: true } });
const ids = new WeakMap();
let serial = 0;
function identity(row) {
  if (!ids.has(row)) ids.set(row, ++serial);
  return ids.get(row);
}
const query = ref(""),
  opened = ref([]);
const original = new WeakMap();
watch(
  opened,
  (keys, old = []) => {
    for (const row of props.config.shortcuts) {
      const id = identity(row);
      if (keys.includes(id) && !old.includes(id))
        original.set(row, JSON.stringify(row));
    }
  },
  { flush: "sync" },
);
function undo(row, index) {
  const saved = original.get(row);
  opened.value = opened.value.filter((key) => key !== identity(row));
  if (!saved) return;
  const before = JSON.parse(saved);
  if (!before.aliases.length) props.config.shortcuts.splice(index, 1);
  else props.config.shortcuts.splice(index, 1, before);
}
const visible = computed(() =>
  props.config.shortcuts
    .map((row, i) => ({ row, i }))
    .filter(
      ({ row }) =>
        props.config.shortcuts.length <= 3 ||
        [row.target, row.description, ...row.aliases]
          .join(" ")
          .toLowerCase()
          .includes(query.value?.trim().toLowerCase() || ""),
    ),
);
watch(
  () => props.config.shortcuts[0],
  (row) => {
    if (row && !row.aliases.length) {
      query.value = "";
      opened.value = [identity(row)];
    }
  },
  { immediate: true },
);
const targets = ["生图", "生图模型", "生图任务", "生图取消", "预设"];
const resolutionChoices = RESOLUTIONS.filter((v) => v !== UNSPECIFIED);
const inputs = Object.fromEntries(
  ["VCombobox", "VTextarea", "VTextField", "VSelect"].map((k) => [
    k,
    { variant: "outlined", density: "comfortable", hideDetails: "auto" },
  ]),
);
const presets = computed(() =>
  props.config.prompt_templates.preset_templates.map((p) => p.name),
);
const personas = computed(() =>
  props.config.prompt_templates.personas.map((p) => p.name),
);
function reset(row) {
  row.parameters = {};
  row.args = "";
}
function previewCommand(row) {
  const alias = row.aliases?.[0] ? "/" + row.aliases[0] : "/快捷指令";
  if (row.target !== "生图") {
    return `${alias} → /${row.target}${row.args ? " " + row.args : ""}`;
  }
  const p = row.parameters || {};
  const args = [
    p.model && modelLabel(props.config, p.model),
    ...(p.presets || []),
    ...(p.personas || []),
    p.pixels || p.ratio,
    !p.pixels && p.resolution,
    p.count && String(p.count),
    p.edit && "编辑",
    p.gif && "gif",
  ].filter(Boolean);
  const sample = "一只猫";
  const head = args.length ? `[${args.join(" ")}] ` : "";
  const body = p.prompt ? `${p.prompt} ${sample}` : sample;
  return `${alias} ${sample} → /生图 ${head}${body}`;
}
function add() {
  props.config.shortcuts.unshift(shortcutDraft());
}
</script>

<style scoped>
.shortcut-preview {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  border-radius: 12px;
  background: var(--stats-surface);
  border: 1px solid var(--stats-border);
}
.shortcut-preview__label {
  font-size: 12px;
  font-weight: 600;
  color: var(--stats-muted);
}
.shortcut-preview code {
  font-size: 13px;
  overflow-wrap: anywhere;
}
.command-row {
  flex: 1;
  min-width: 0;
  text-align: left;
  display: grid;
  grid-template-columns: 2fr 1fr 2fr;
  gap: 8px;
  overflow-wrap: anywhere;
}
@media (max-width: 650px) {
  .command-row {
    grid-template-columns: 1fr;
  }
}
</style>
