<template>
  <div>
    <ModelSelector
      :model-value="''"
      :label="label"
      placeholder="选择渠道"
      :options="available"
      @update:model-value="add"
    />
    <div
      v-for="(key, i) in modelValue"
      :key="key"
      class="ordered-item"
      draggable="true"
      @dragstart="drag = i"
      @dragover.prevent
      @drop.prevent="move(drag, i)"
      @dragend="drag = -1"
    >
      <span>{{ i + 1 }}</span>
      <strong
        :class="{ 'text-error': !options.some((o) => o.value === key) }"
        >{{ key }}</strong
      >
      <v-btn
        icon="$arrowUp"
        aria-label="上移"
        size="small"
        variant="text"
        :disabled="!i"
        @click="move(i, i - 1)"
      />
      <v-btn
        icon="$arrowDown"
        aria-label="下移"
        size="small"
        variant="text"
        :disabled="i === modelValue.length - 1"
        @click="move(i, i + 1)"
      />
      <DeleteButton
        label="移出回退链"
        @remove="
          emit(
            'update:modelValue',
            modelValue.filter((v) => v !== key),
          )
        "
      />
    </div>
  </div>
</template>
<script setup>
import { computed, ref } from "vue";
import ModelSelector from "../common/ModelSelector.vue";
import DeleteButton from "../common/DeleteButton.vue";
const props = defineProps({ options: Array, modelValue: Array, label: String });
const emit = defineEmits(["update:modelValue"]);
const drag = ref(-1);
const available = computed(() =>
  props.options.filter((o) => !props.modelValue.includes(o.value)),
);
function add(key) {
  if (key && !props.modelValue.includes(key))
    emit("update:modelValue", [...props.modelValue, key]);
}
function move(from, to) {
  if (from < 0 || from === to) return;
  const rows = [...props.modelValue];
  rows.splice(to, 0, ...rows.splice(from, 1));
  emit("update:modelValue", rows);
}
</script>
<style scoped>
.ordered-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding-block: 8px;
  border-bottom: 1px solid var(--stats-border);
}
.ordered-item strong {
  flex: 1;
  overflow-wrap: anywhere;
  font-size: 14px;
}
</style>
