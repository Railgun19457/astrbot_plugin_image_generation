<template>
  <div class="stat-card artist-catalog">
    <v-tabs model-value="nai-artists" color="primary" @update:model-value="emit('configure', $event)">
      <v-tab value="preset" prepend-icon="$layers">预设</v-tab>
      <v-tab value="persona" prepend-icon="$users">人设</v-tab>
      <v-tab value="nai-artists">NAI 画师库</v-tab>
    </v-tabs>
    <div class="catalog-heading">
      <div>
        <h2 class="text-h6">NovelAI V5 可选画师库</h2>
        <p class="text-medium-emphasis">A–O 分类；仅为已启用的 NovelAI 提示词优化器提供候选，可全部留空。</p>
      </div>
      <div class="d-flex flex-wrap align-center ga-2">
        <v-btn variant="text" :disabled="busy || dirty" @click="load">重新加载</v-btn>
        <v-btn variant="outlined" :disabled="busy || !dirty" @click="discard">放弃修改</v-btn>
        <v-btn color="primary" :loading="busy" :disabled="!revision || !dirty" @click="save">保存画师库</v-btn>
      </div>
    </div>
    <v-alert v-if="message" :type="messageError ? 'error' : 'success'" variant="tonal" :text="message" />
    <div v-if="revision">
      <p class="text-medium-emphasis my-3">共 {{ total }} 个分类标签（跨分类可重复）。每行一个完整的 artist: 标签，不输入逗号、权重或其他提示词。保存后只影响后续任务。</p>
      <v-select
        v-model="selected"
        :items="choices"
        item-title="title"
        item-value="value"
        label="选择美术分类"
        variant="outlined"
        density="comfortable"
        :disabled="busy"
        hide-details
      />
      <v-textarea
        v-model="draft[selected]"
        :label="selected + ' 分类标签'"
        :placeholder="'artist:example'"
        :disabled="busy"
        variant="outlined"
        rows="10"
        hide-details
        auto-grow
        class="mt-4 artist-tags"
      />
      <p class="text-medium-emphasis mt-2">{{ tags(selected).length }} 个标签；资料保存在插件数据目录，更新插件不覆盖。</p>
    </div>
    <v-progress-linear v-else-if="busy" indeterminate color="primary" />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { apiGet, apiPost } from "../api";

const props = defineProps({ refreshKey: { type: Number, default: 0 } });
const emit = defineEmits(["configure"]);
const groups = ref({});
const selected = ref("A");
const revision = ref("");
const busy = ref(false);
const message = ref("");
const messageError = ref(false);
const draft = reactive({});
const original = reactive({});
const codes = computed(() => Object.keys(groups.value).sort());
const choices = computed(() => codes.value.map(code => ({
  title: code + " · " + groups.value[code].label + " (" + tags(code).length + ")",
  value: code,
})));
const tags = code => String(draft[code] || "").split(/\r?\n/).map(line => line.trim()).filter(Boolean);
const total = computed(() => codes.value.reduce((count, code) => count + tags(code).length, 0));
const dirty = computed(() => codes.value.some(code => draft[code] !== original[code]));

function apply(data) {
  groups.value = data.categories;
  revision.value = data.revision;
  for (const [code, group] of Object.entries(data.categories)) {
    draft[code] = original[code] = group.tags.join("\n");
  }
  if (!Object.hasOwn(groups.value, selected.value)) selected.value = codes.value[0];
}

function discard() {
  for (const code of codes.value) draft[code] = original[code];
  message.value = "";
}

async function load() {
  if (busy.value || dirty.value) return;
  busy.value = true;
  message.value = "";
  try {
    apply(await apiGet("page/nai/artist-catalog"));
  } catch (error) {
    messageError.value = true;
    message.value = error?.message || "画师库加载失败";
  } finally {
    busy.value = false;
  }
}

async function save() {
  if (busy.value || !dirty.value || !revision.value) return;
  busy.value = true;
  message.value = "";
  try {
    const data = await apiPost("page/nai/artist-catalog/save", {
      revision: revision.value,
      tags: Object.fromEntries(codes.value.map(code => [code, tags(code)])),
    });
    apply(data);
    messageError.value = false;
    message.value = "画师库已保存，新任务将使用新版本";
  } catch (error) {
    messageError.value = true;
    message.value = error?.message || "画师库保存失败";
  } finally {
    busy.value = false;
  }
}

function guardUnload(event) {
  if (!dirty.value) return;
  event.preventDefault();
  event.returnValue = "";
}
onMounted(() => {
  load();
  window.addEventListener("beforeunload", guardUnload);
});
onBeforeUnmount(() => window.removeEventListener("beforeunload", guardUnload));
watch(() => props.refreshKey, load);
</script>

<style scoped>
.artist-catalog {
  padding: 18px;
}
.catalog-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 20px 0;
}
.artist-tags :deep(textarea) {
  font-family: monospace;
}
</style>
