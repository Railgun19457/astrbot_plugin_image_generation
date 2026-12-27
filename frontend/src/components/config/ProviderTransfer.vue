<template>
  <v-expansion-panels>
    <v-expansion-panel class="stat-card">
      <v-expansion-panel-title>协议模板导入与导出</v-expansion-panel-title>
      <v-expansion-panel-text>
    <p class="section-subtitle my-3">
      导出仅保留通用协议骨架。地址、模型、私有字段及嵌套凭据将替换为虚构示例；请勿作为备份。导入不发起请求，使用前请核对所有接口与鉴权。
    </p>
    <div class="d-flex flex-wrap ga-2">
      <v-btn
        v-for="(item, key) in examples"
        :key="key"
        size="small"
        variant="tonal"
        @click="
          text = JSON.stringify(
            { template_version: 1, provider: item },
            null,
            2,
          )
        "
        >{{ key }}</v-btn
      >
    </div>
    <v-file-input
      class="mt-4"
      label="读取 JSON 模板"
      accept=".json"
      density="compact"
      hide-details
      @update:model-value="load"
    />
    <FormField kind="textarea"
      v-model="text"
      class="mt-3"
      label="粘贴或预览 JSON"
      rows="6"
      variant="outlined"
      :error-messages="error"
    />
    <template v-if="draft">
      <p>
        {{ draft.name }} · {{ draft.base_url }} ·
        {{ draft.available_models.length }} 个模型
      </p>
      <p v-if="conflict >= 0" class="text-warning">
        同名覆盖会清除原密钥与本地设置。变化字段：{{ changes.join("、") }}
      </p>
      <v-checkbox
        v-if="conflict >= 0"
        v-model="confirmed"
        label="确认整项覆盖"
        hide-details
      />
      <v-btn
        class="my-2"
        color="primary"
        :disabled="conflict >= 0 && !confirmed"
        @click="apply"
        >导入到配置草稿</v-btn
      >
    </template>
    <div class="d-flex flex-wrap ga-2 mt-3">
      <v-btn
        v-for="item in exportable"
        :key="item.name"
        variant="text"
        @click="save(item)"
        >导出 {{ item.name }} 骨架</v-btn
      >
    </div>
      </v-expansion-panel-text>
    </v-expansion-panel>
  </v-expansion-panels>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { examples, preview, portable } from "../../providerTemplates";
const props = defineProps({ providers: Array });
const emit = defineEmits(["apply"]);
const text = ref(""),
  confirmed = ref(false);
watch(text, () => {
  confirmed.value = false;
});
const exportable = computed(() =>
  props.providers.filter((p) =>
    ["custom_http", "openai"].includes(p.__template_key),
  ),
);
const parsed = computed(() => {
  if (!text.value.trim()) return {};
  try {
    return { draft: preview(text.value) };
  } catch (e) {
    return { error: e.message };
  }
});
const draft = computed(() => parsed.value.draft);
const error = computed(() => parsed.value.error || "");
const conflict = computed(() =>
  props.providers.findIndex((p) => p.name === draft.value?.name),
);
const changes = computed(() => {
  const old = props.providers[conflict.value] || {};
  return [
    ...new Set([...Object.keys(old), ...Object.keys(draft.value)]),
  ].filter((k) => JSON.stringify(old[k]) !== JSON.stringify(draft.value[k]));
});
async function load(input) {
  const file = Array.isArray(input) ? input[0] : input;
  if (file)
    text.value = file.size <= 262144 ? await file.text() : "文件超过大小上限";
}
function apply() {
  emit("apply", draft.value, conflict.value);
  text.value = "";
}
function save(item) {
  text.value = portable(item);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([text.value], { type: "application/json" }),
  );
  a.download = "provider-template.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
</script>
<style scoped>
summary {
  cursor: pointer;
  font-weight: 600;
}
</style>
