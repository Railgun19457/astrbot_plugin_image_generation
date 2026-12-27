<template>
  <TransitionGroup name="sortable-list" tag="div" class="sortable-list">
    <div
      v-for="(item, index) in items"
      :key="resolveKey(item, index)"
      class="sortable-row"
      :class="{ 'sortable-row--dragging': dragKey === resolveKey(item, index) }"
      :draggable="!disabled"
      @dragstart="onDragStart(item, index, $event)"
      @dragenter.prevent="onDragEnter(index)"
      @dragover.prevent
      @dragend="onDragEnd"
    >
      <span class="sortable-handle" title="拖动排序" aria-label="拖动排序">
        <svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor">
          <circle cx="5.5" cy="3.5" r="1.3" />
          <circle cx="10.5" cy="3.5" r="1.3" />
          <circle cx="5.5" cy="8" r="1.3" />
          <circle cx="10.5" cy="8" r="1.3" />
          <circle cx="5.5" cy="12.5" r="1.3" />
          <circle cx="10.5" cy="12.5" r="1.3" />
        </svg>
      </span>
      <span class="sortable-rank">{{ index + 1 }}</span>

      <div class="sortable-main">
        <slot :item="item" :index="index" />
      </div>

      <div class="sortable-ops">
        <v-btn
          icon="$arrowUp"
          aria-label="上移"
          size="small"
          variant="text"
          :disabled="disabled || index === 0"
          @click="$emit('move', index, index - 1)"
        />
        <v-btn
          icon="$arrowDown"
          aria-label="下移"
          size="small"
          variant="text"
          :disabled="disabled || index === items.length - 1"
          @click="$emit('move', index, index + 1)"
        />
        <slot name="actions" :item="item" :index="index" />
      </div>
    </div>
  </TransitionGroup>
</template>

<script setup>
import { ref } from "vue";

const props = defineProps({
  items: { type: Array, default: () => [] },
  itemKey: { type: [String, Function], default: null },
  disabled: Boolean,
});

const emit = defineEmits(["move"]);
const dragIndex = ref(-1);
const dragKey = ref("");

function resolveKey(item, index) {
  if (typeof props.itemKey === "function") return props.itemKey(item, index);
  if (typeof props.itemKey === "string" && item && typeof item === "object") {
    return item[props.itemKey];
  }
  return item;
}

function onDragStart(item, index, event) {
  if (props.disabled) return;
  dragIndex.value = index;
  dragKey.value = resolveKey(item, index);
  if (event?.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", String(dragKey.value));
  }
}

function onDragEnter(targetIndex) {
  if (props.disabled || dragIndex.value < 0 || dragIndex.value === targetIndex) {
    return;
  }
  emit("move", dragIndex.value, targetIndex);
  dragIndex.value = targetIndex;
}

function onDragEnd() {
  dragIndex.value = -1;
  dragKey.value = "";
}
</script>

<style scoped>
.sortable-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.sortable-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 14px;
  border: 1px solid var(--stats-border);
  border-radius: 12px;
  background: var(--stats-surface);
  font-size: 14px;
  cursor: grab;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease,
    background-color 0.16s ease,
    opacity 0.16s ease;
}

.sortable-row:hover {
  border-color: var(--stats-border-strong);
}

.sortable-row--dragging {
  cursor: grabbing;
  opacity: 0.6;
  border-color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.08);
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.1);
}

.sortable-handle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--stats-muted);
  padding: 2px;
  flex-shrink: 0;
  cursor: grab;
}

.sortable-row:hover .sortable-handle {
  color: rgb(var(--v-theme-primary));
}

.sortable-rank {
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

.sortable-main {
  flex: 1;
  min-width: 140px;
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  overflow-wrap: anywhere;
}

.sortable-ops {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
  flex-shrink: 0;
}

.sortable-list-move {
  transition: transform 0.24s cubic-bezier(0.2, 0.8, 0.2, 1);
}
</style>
