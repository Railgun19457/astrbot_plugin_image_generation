<template>
  <div>
    <ModelSelector
      :model-value="''"
      :label="label"
      :placeholder="placeholder"
      :options="available"
      @update:model-value="add"
    />
    <SortableList
      v-if="modelValue.length"
      class="mt-3"
      :items="modelValue"
      @move="move"
    >
      <template #default="{ item: key }">
        <strong
          class="ordered-name"
          :class="{ 'text-error': !hasOption(key) }"
          :title="optionTitle(key)"
        >
          {{ optionTitle(key) }}
        </strong>
      </template>
      <template #actions="{ item: key }">
        <DeleteButton
          label="移除"
          @remove="
            emit(
              'update:modelValue',
              modelValue.filter((v) => v !== key),
            )
          "
        />
      </template>
    </SortableList>
  </div>
</template>

<script setup>
import { computed } from "vue";
import ModelSelector from "../common/ModelSelector.vue";
import SortableList from "../common/SortableList.vue";
import DeleteButton from "../common/DeleteButton.vue";

const props = defineProps({
  options: { type: Array, default: () => [] },
  modelValue: { type: Array, default: () => [] },
  label: { type: String, default: "添加备用模型" },
  placeholder: { type: String, default: "选择并添加到回退顺序" },
});
const emit = defineEmits(["update:modelValue"]);

const optionMap = computed(
  () => new Map(props.options.map((o) => [o.value?.toLowerCase(), o])),
);

function hasOption(key) {
  return optionMap.value.has(String(key || "").toLowerCase());
}

function optionTitle(key) {
  return optionMap.value.get(String(key || "").toLowerCase())?.title || key;
}

const available = computed(() =>
  props.options.filter(
    (o) =>
      !props.modelValue.some(
        (v) => v.toLowerCase() === String(o.value || "").toLowerCase(),
      ),
  ),
);

function add(key) {
  if (
    key &&
    !props.modelValue.some((v) => v.toLowerCase() === key.toLowerCase())
  ) {
    emit("update:modelValue", [...props.modelValue, key]);
  }
}

function move(from, to) {
  if (from < 0 || from === to || to < 0 || to >= props.modelValue.length) return;
  const rows = [...props.modelValue];
  rows.splice(to, 0, ...rows.splice(from, 1));
  emit("update:modelValue", rows);
}
</script>

<style scoped>
.ordered-name {
  font-size: 14px;
  overflow-wrap: anywhere;
}
</style>
