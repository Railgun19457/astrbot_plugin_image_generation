<template>
  <div>
    <ModelSelector
      :model-value="''"
      :label="label"
      :placeholder="placeholder"
      :options="available"
      @update:model-value="add"
    />
    <TransitionGroup
      v-if="modelValue.length"
      name="ordered-list"
      tag="div"
      class="ordered-list mt-3"
    >
      <div
        v-for="(key, i) in modelValue"
        :key="key"
        class="ordered-item"
        :class="{ 'ordered-item--dragging': dragKey === key }"
        draggable="true"
        @dragstart="onDragStart(key, i, $event)"
        @dragenter.prevent="onDragEnter(i)"
        @dragover.prevent
        @dragend="onDragEnd"
      >
        <span class="drag-handle" title="拖动排序" aria-label="拖动排序">
          <svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor">
            <circle cx="5.5" cy="3.5" r="1.3" />
            <circle cx="10.5" cy="3.5" r="1.3" />
            <circle cx="5.5" cy="8" r="1.3" />
            <circle cx="10.5" cy="8" r="1.3" />
            <circle cx="5.5" cy="12.5" r="1.3" />
            <circle cx="10.5" cy="12.5" r="1.3" />
          </svg>
        </span>
        <span class="ordered-rank">{{ i + 1 }}</span>
        <strong
          class="ordered-name"
          :class="{ 'text-error': !hasOption(key) }"
          :title="optionTitle(key)"
        >
          {{ optionTitle(key) }}
        </strong>
        <div class="ordered-ops">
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
            label="移除"
            @remove="
              emit(
                'update:modelValue',
                modelValue.filter((v) => v !== key),
              )
            "
          />
        </div>
      </div>
    </TransitionGroup>
  </div>
</template>
<script setup>
import { computed, ref } from "vue";
import ModelSelector from "../common/ModelSelector.vue";
import DeleteButton from "../common/DeleteButton.vue";

const props = defineProps({
  options: { type: Array, default: () => [] },
  modelValue: { type: Array, default: () => [] },
  label: { type: String, default: "添加备用模型" },
  placeholder: { type: String, default: "选择并添加到回退顺序" },
});
const emit = defineEmits(["update:modelValue"]);
const drag = ref(-1);
const dragKey = ref("");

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

function onDragStart(key, index, event) {
  drag.value = index;
  dragKey.value = key;
  if (event?.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", key);
  }
}

function onDragEnter(targetIndex) {
  if (drag.value < 0 || drag.value === targetIndex) return;
  move(drag.value, targetIndex);
  drag.value = targetIndex;
}

function onDragEnd() {
  drag.value = -1;
  dragKey.value = "";
}
</script>
<style scoped>
.ordered-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ordered-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 12px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  cursor: grab;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease,
    background-color 0.16s ease,
    opacity 0.16s ease;
}

.ordered-item:hover {
  border-color: var(--stats-border-strong);
}

.ordered-item--dragging {
  cursor: grabbing;
  opacity: 0.6;
  border-color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.08);
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.1);
}

.drag-handle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--stats-muted);
  padding: 2px;
  flex-shrink: 0;
  cursor: grab;
}

.ordered-item:hover .drag-handle {
  color: rgb(var(--v-theme-primary));
}

.ordered-rank {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
  flex-shrink: 0;
}

.ordered-name {
  flex: 1;
  min-width: 120px;
  overflow-wrap: anywhere;
  font-size: 14px;
}

.ordered-ops {
  display: flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}

.ordered-list-move {
  transition: transform 0.24s cubic-bezier(0.2, 0.8, 0.2, 1);
}
</style>
