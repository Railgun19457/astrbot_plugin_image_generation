<template>
  <FormField
    kind="autocomplete"
    :model-value="modelValue"
    :items="items"
    :custom-filter="filterItem"
    :label="label"
    hide-details="auto"
    :clearable="clearable"
    :placeholder="placeholder"
    no-data-text="没有匹配的模型"
    @update:model-value="$emit('update:modelValue', $event ?? '')"
  >
    <template #item="{ props: option, item }">
      <v-list-subheader
        v-if="item.raw?.header"
        class="text-caption font-weight-bold text-medium-emphasis"
      >
        {{ item.raw.title }}
      </v-list-subheader>
      <v-list-item v-else v-bind="option" :subtitle="item.raw?.subtitle" />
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

  clearable: { type: Boolean, default: true },
  label: { type: String, default: "模型" },
  placeholder: { type: String, default: "继承默认设置" },
});
defineEmits(["update:modelValue"]);

const GROUP_TITLES = {
  route: "自动路由",
  logical: "图像模型",
  exact: "指定供应商",
};

function filterItem(_, q, item) {
  const raw = item?.raw;
  if (raw?.header) return !q?.trim();
  return [item.title, item.value, ...(raw?.aliases || [])]
    .join(" ")
    .toLowerCase()
    .includes(String(q || "").toLowerCase());
}

const items = computed(() => {
  const list = props.options ?? modelOptions(props.config, props.exactOnly);
  const groupsPresent = new Set(list.map((o) => o?.group).filter(Boolean));
  if (groupsPresent.size < 2) return list;
  const out = [];
  let lastGroup = "";
  for (const item of list) {
    const g = item?.group || "";
    if (g && g !== lastGroup && GROUP_TITLES[g]) {
      out.push({
        header: true,
        title: GROUP_TITLES[g],
        value: "__header_" + g,
        props: { disabled: true },
      });
      lastGroup = g;
    }
    out.push(item);
  }
  return out;
});
</script>
