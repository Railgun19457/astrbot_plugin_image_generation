<template>
  <section v-if="rows.length" class="mb-6">
    <details class="command-overview">
      <summary class="py-2">
        <strong>自动指令管理</strong>
        <span class="text-caption ml-2">已生效 {{ count }} 条 · 共 {{ rows.length }} 项</span>
      </summary>
      <FormField v-if="rows.length > 5" v-model="query" kind="text-field"
        placeholder="搜索名称、别名或类型" clearable hide-details density="compact" />
      <p class="text-caption mb-2">
        {{ dirty ? "列表显示已保存的状态。请先保存或撤销其他草稿，再编辑指令。" : "手动接管的指令使用下方手动配置，不重复计数。" }}
      </p>
      <div class="command-list">
        <div v-for="row in filtered" :key="row.kind + ':' + row.name"
          class="d-flex align-center flex-wrap ga-2 py-2 border-b">
          <span class="text-caption">{{ row.kind }}</span>
          <strong class="text-break">{{ row.name }}</strong>
          <v-chip v-for="alias in row.active" :key="alias" color="primary" size="small">/{{ alias }}</v-chip>
          <v-chip v-for="alias in row.manual" :key="alias" size="small">/{{ alias }} · 手动接管</v-chip>
          <v-chip v-for="alias in row.skipped" :key="alias" color="warning" size="small">/{{ alias }} · 已跳过</v-chip>
          <span v-if="row.excluded" class="text-caption">已排除</span>
          <v-spacer />
          <v-btn variant="text" size="small" :disabled="dirty" @click="edit(row)">编辑</v-btn>
          <v-btn variant="tonal" size="small" :disabled="dirty"
            @click="save(row, { ...settings(row), excluded: !row.excluded })">
            {{ row.excluded ? "恢复" : "排除" }}
          </v-btn>
        </div>
        <p v-if="!filtered.length">没有匹配的自动指令</p>
      </div>
    </details>
    <v-dialog v-model="opened" max-width="520" :persistent="busy">
      <v-card v-if="current" class="pa-5">
        <h3 class="mb-3">{{ current.kind }} · {{ current.name }}</h3>
        <AutoShortcut v-model="options" :name="current.default" :model-aliases="current.model_aliases" enabled />
        <v-card-actions>
          <v-spacer />
          <v-btn :disabled="busy" @click="opened = false">取消</v-btn>
          <v-btn color="primary" variant="tonal" :loading="busy" @click="save(current, options)">保存指令</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </section>
</template>
<script setup>
import { computed, inject, ref } from "vue";
import AutoShortcut from "./AutoShortcut.vue";
import { copy } from "../../composables/configDraft.mjs";

const props = defineProps({ config: { type: Object, required: true } });
const { rows, dirty, save: persist } = inject("automaticCommands");
const notify = inject("notify");
const query = ref("");
const opened = ref(false);
const busy = ref(false);
const current = ref(null);
const options = ref({});
const count = computed(() => rows.value.reduce((sum, row) => sum + row.active.length, 0));
const filtered = computed(() => {
  const word = (query.value || "").trim().toLowerCase();
  return rows.value.filter(row => [row.kind, row.name, ...row.active, ...row.manual, ...row.skipped]
    .some(text => text.toLowerCase().includes(word)));
});
function settings(row) {
  const cfg = props.config;
  const source = row.kind === "模型"
    ? Object.entries(cfg.models).find(([id]) => id.toLowerCase() === row.name.toLowerCase())?.[1]
    : cfg.prompt_templates[row.kind === "人设" ? "personas" : "preset_templates"]
        .find(item => item.name.trim() === row.name);
  return source?.auto_shortcut || {};
}
function edit(row) {
  current.value = row;
  options.value = copy(settings(row));
  opened.value = true;
}
async function save(row, next) {
  if (busy.value) return;
  busy.value = true;
  try {
    await persist(row, next);
    opened.value = false;
  } catch (error) {
    notify(error.message || "指令保存失败", "error");
  } finally {
    busy.value = false;
  }
}
</script>
<style scoped>
.command-overview > summary { cursor: pointer; user-select: none; }
.command-overview > summary::marker { color: rgb(var(--v-theme-primary)); }
.command-list { max-height: 360px; overflow-y: auto; }
</style>
