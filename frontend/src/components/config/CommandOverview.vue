<template>
  <section class="stat-card panel-card">
    <div class="card-head">
      <h2 class="section-title">快捷指令</h2>
      <v-btn color="primary" variant="tonal" @click="add">新增指令</v-btn>
    </div>
    <v-text-field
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
      <v-expansion-panels v-model="opened" multiple>
        <v-expansion-panel
          v-for="{ row, i } in visible"
          :key="identity(row)"
          :value="identity(row)"
        >
          <v-expansion-panel-title>
            {{ row.enabled === false ? "已停用 · " : ""
            }}{{ row.aliases.map((a) => "/" + a).join(" · ") || "新指令" }} →
            {{ row.target }}
          </v-expansion-panel-title>
          <v-expansion-panel-text>
            <div class="cfg-grid">
              <v-combobox
                v-model="row.aliases"
                :autofocus="!row.aliases.length"
                label="指令别名"
                hint="输入后按回车，不带 /"
                multiple
                chips
                closable-chips
              />
              <v-select
                v-model="row.target"
                label="目标指令"
                :items="targets"
                @update:model-value="reset(row)"
              />
              <v-text-field v-model="row.description" label="说明" />
              <v-switch
                v-model="row.enabled"
                label="启用"
                color="primary"
                hide-details
              />
              <template v-if="row.target === '生图'">
                <ModelSelector
                  v-model="row.parameters.model"
                  :config="config"
                  automatic
                />
                <v-select
                  v-model="row.parameters.presets"
                  label="预设"
                  :items="presets"
                  multiple
                  chips
                />
                <v-select
                  v-model="row.parameters.personas"
                  label="人设"
                  :items="personas"
                  multiple
                  chips
                />
                <v-text-field
                  v-model.number="row.parameters.count"
                  label="数量"
                  type="number"
                  min="1"
                />
                <v-text-field
                  v-model="row.parameters.ratio"
                  label="比例"
                  placeholder="16:9"
                />
                <v-select
                  v-model="row.parameters.resolution"
                  label="分辨率"
                  :items="['1K', '1.5K', '2K', '4K']"
                  clearable
                />
                <v-text-field
                  v-model="row.parameters.pixels"
                  label="像素尺寸"
                  hint="与比例、分辨率互斥"
                  placeholder="1216x832"
                />
                <v-textarea
                  v-model="row.parameters.prompt"
                  label="前置提示词"
                  rows="2"
                />
                <v-switch
                  v-model="row.parameters.edit"
                  label="编辑"
                  hide-details
                />
                <v-switch
                  v-model="row.parameters.gif"
                  label="GIF"
                  hide-details
                />
              </template>
              <v-text-field
                v-else
                v-model="row.args"
                label="默认子命令和参数"
              />
            </div>
            <v-btn variant="text" @click="undo(row, i)">撤销本次编辑</v-btn>
            <DeleteButton
              label="删除快捷指令"
              confirm="从草稿移除此快捷指令及全部别名？"
              @remove="config.shortcuts.splice(i, 1)"
            />
          </v-expansion-panel-text>
        </v-expansion-panel>
      </v-expansion-panels>
    </v-defaults-provider>
  </section>
</template>
<script setup>
import DeleteButton from "../common/DeleteButton.vue";
import { shortcutDraft } from "./commands.mjs";
import ModelSelector from "../common/ModelSelector.vue";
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
const inputs = Object.fromEntries(
  ["VCombobox", "VTextarea", "VTextField", "VSelect"].map((k) => [
    k,
    { variant: "outlined", density: "comfortable", hideDetails: "auto" },
  ]),
);
const presets = computed(() =>
  props.config.prompt_templates.preset_templates.map((p) => p.preset_name),
);
const personas = computed(() =>
  props.config.prompt_templates.personas.map((p) => p.persona_name),
);
function reset(row) {
  row.parameters = {};
  row.args = "";
}
function add() {
  props.config.shortcuts.unshift(shortcutDraft());
}
</script>
