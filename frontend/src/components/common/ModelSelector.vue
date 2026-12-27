<template>
  <FormField kind="autocomplete"
    :model-value="modelValue"
    :items="items" :custom-filter="(_,q,i)=>[i.title,i.value,...(i.raw.aliases||[])].join(' ').toLowerCase().includes(q.toLowerCase())"
    :label="label"
    hide-details="auto"
    :clearable="clearable"
    :placeholder="placeholder"
    no-data-text="没有匹配的模型"
    @update:model-value="$emit('update:modelValue', $event ?? '')"
  >
    <template #item="{ props: option, item }">
      <v-list-item v-bind="option" :subtitle="item.raw.subtitle" />
    </template>
  </FormField>
</template>
<script setup>
import { computed } from "vue";
import { modelOptions } from "../../composables/modelCatalog.mjs";
const props = defineProps({
  modelValue: String,
  config: Object,
  options: Array,
  exactOnly: Boolean,
  automatic: Boolean,
  clearable: { type: Boolean, default: true },
  label: { type: String, default: "模型" },
  placeholder: { type: String, default: "继承默认设置" },
});
defineEmits(["update:modelValue"]);
const items = computed(() => [
  ...(props.automatic ? [{ title: "自动选模", value: "自动" }] : []),
  ...(props.options ?? modelOptions(props.config, props.exactOnly)),
]);
</script>
