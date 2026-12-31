<script setup>
import { computed } from "vue";
import SchemaField from "./SchemaField.vue";
const props = defineProps({
  specs: Object,
  negative: Boolean,
  modelValue: Object,
});
const emit = defineEmits(["update:modelValue"]);
const fields = computed(() => ({
  ...(props.negative
    ? {
        negative_prompt: {
          type: "text",
          description: "负面提示词",
          hint: "关闭时继承默认值。启用后留空可清除默认值。",
        },
      }
    : {}),
  ...props.specs,
}));
function update(key, value) {
  const next = { ...props.modelValue };
  if (value === undefined) delete next[key];
  else next[key] = value;
  emit("update:modelValue", next);
}
function toggle(key, meta, enabled) {
  const initial =
    meta.default ??
    (meta.type !== "list" ? meta.options?.[0] : undefined) ??
    (meta.type === "bool"
      ? false
      : meta.type === "list"
        ? []
        : ["int", "float"].includes(meta.type)
          ? (meta.min ?? 0)
          : "");
  update(key, enabled ? initial : undefined);
}
</script>
<template>
  <div v-if="Object.keys(fields).length" class="editor-stack">
    <div v-for="(meta, key) in fields" :key="key">
      <v-switch
        :label="'覆盖' + (meta.description || key)"
        color="primary"
        density="compact"
        hide-details
        :model-value="Object.hasOwn(modelValue || {}, key)"
        @update:model-value="toggle(key, meta, $event)"
      />
      <SchemaField
        v-if="Object.hasOwn(modelValue || {}, key)"
        :meta="meta"
        :label="meta.description || key"
        :model-value="modelValue[key]"
        @update:model-value="update(key, $event)"
      />
    </div>
  </div>
</template>
