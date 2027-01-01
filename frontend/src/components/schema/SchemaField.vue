<script setup>
import { computed, ref, inject, onBeforeUnmount } from "vue";
import ConfigField from "../config/ConfigField.vue";
import HelpTip from "../common/HelpTip.vue";

const props = defineProps({
  meta: { type: Object, required: true },
  label: { type: String, required: true },
  error: String,
});
const value = defineModel();
const jsonError = ref("");
const invalidFields = inject("invalidSchemaFields", null);
const fieldId = Symbol();
onBeforeUnmount(() => invalidFields?.delete(fieldId));
function updateJson(raw) {
  try {
    value.value = JSON.parse(raw);
    jsonError.value = "";
    invalidFields?.delete(fieldId);
  } catch {
    jsonError.value = "请填写合法 JSON";
    invalidFields?.add(fieldId);
  }
}
function visible(fields, row) {
  return Object.entries(fields || {}).filter(([, meta]) =>
    Object.entries(meta.condition || {}).every(([k, v]) => row?.[k] === v),
  );
}
function add(type, template) {
  const row = Object.fromEntries(
    Object.entries(template.items)
      .filter(([, m]) => "default" in m)
      .map(([k, m]) => [k, JSON.parse(JSON.stringify(m.default))]),
  );
  value.value = [...(value.value || []), { type, ...row }];
}
const options = computed(() =>
  (props.meta.options || []).map((item, index) => ({
    value: item,
    title:
      props.meta.labels?.[index] ||
      (item === "" ? "默认 / 不发送" : String(item)),
  })),
);
</script>

<template>
  <div v-if="meta.type === 'object'" class="editor-stack">
    <strong>{{ label }}</strong>
    <SchemaField
      v-for="[key, child] in visible(meta.items, value)"
      :key="key"
      :label="child.description || key"
      :meta="child"
      :model-value="value?.[key]"
      @update:model-value="value = { ...value, [key]: $event }"
    />
  </div>
  <div v-else-if="meta.type === 'template_list'" class="editor-stack">
    <strong>{{ label }}</strong>
    <section v-for="(row, index) in value" :key="index" class="panel-card">
      <SchemaField
        v-for="[key, child] in visible(meta.templates[row.type].items, row)"
        :key="key"
        :label="child.description || key"
        :meta="child"
        v-model="row[key]"
      />
      <v-btn variant="text" @click="value.splice(index, 1)">删除条目</v-btn>
    </section>
    <v-btn
      v-for="(template, type) in meta.templates"
      :key="type"
      @click="add(type, template)"
      >添加{{ template.name || type }}</v-btn
    >
  </div>
  <ConfigField
    v-else-if="meta.type === 'json'"
    :label="label"
    :error="jsonError"
  >
    <FormField
      kind="textarea"
      :model-value="JSON.stringify(value, null, 2)"
      @update:model-value="updateJson"
      rows="5"
    />
  </ConfigField>
  <div v-else-if="meta.type === 'bool'" class="setting-switch-card">
    <div class="d-flex ga-2 align-center">
      <div class="setting-switch-card__title">
        {{ label }}
      </div>
      <HelpTip v-if="meta.hint" :text="meta.hint" />
    </div>
    <v-switch v-model="value" color="primary" inset hide-details />
  </div>

  <ConfigField
    v-else-if="
      !['list', 'file'].includes(meta.type) && Array.isArray(meta.options)
    "
    :label="label"
    :description="meta.hint"
  >
    <FormField
      kind="select"
      v-model="value"
      :items="options"
      item-title="title"
      item-value="value"
      variant="outlined"
      density="comfortable"
      hide-details="auto"
    />
  </ConfigField>

  <ConfigField
    v-else-if="meta.type === 'int' || meta.type === 'float'"
    :label="label"
    :description="meta.hint"
  >
    <FormField
      kind="text-field"
      v-model.number="value"
      type="number"
      :min="meta.min ?? meta.slider?.min"
      :max="meta.max ?? meta.slider?.max"
      :step="meta.step ?? meta.slider?.step ?? 1"
      variant="outlined"
      density="comfortable"
      hide-details="auto"
    />
  </ConfigField>

  <ConfigField
    v-else-if="meta.type === 'list'"
    :label="label"
    :description="meta.hint"
  >
    <FormField
      kind="combobox"
      v-model="value"
      :items="meta.options || []"
      placeholder="输入后按回车添加"
      multiple
      chips
      closable-chips
      variant="outlined"
      density="comfortable"
      hide-details="auto"
    />
  </ConfigField>

  <ConfigField
    v-else-if="meta.editor_mode || meta.type === 'text'"
    :label="label"
    :description="meta.hint"
    :badge="meta.editor_language === 'json' ? 'JSON' : ''"
    :error="error"
  >
    <FormField
      kind="textarea"
      v-model="value"
      :placeholder="
        meta.editor_language === 'json' ? '填写合法的 JSON 内容' : '填写内容'
      "
      rows="6"
      auto-grow
      variant="outlined"
      hide-details
      :class="{ 'mono-textarea': meta.editor_mode }"
    />
  </ConfigField>

  <ConfigField v-else :label="label" :description="meta.hint">
    <FormField
      kind="text-field"
      v-model="value"
      :type="meta.secret ? 'password' : 'text'"
      :readonly="meta.readonly"
      :placeholder="meta.placeholder || '填写参数值'"
      variant="outlined"
      density="comfortable"
      hide-details="auto"
    />
  </ConfigField>
</template>

<style scoped>
.mono-textarea :deep(textarea) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13.5px;
  line-height: 1.55;
}
</style>
