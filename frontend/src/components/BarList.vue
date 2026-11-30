<template>
  <div>
    <div v-if="!items.length" class="empty-line">
      {{ emptyText }}
    </div>
    <div v-for="item in items" :key="item.name" class="bar-row">
      <div class="bar-head">
        <span class="bar-name" :title="item.name">{{ item.name }}</span>
        <span class="bar-value">
          <strong class="bar-count">{{ item.count }}</strong>
          <span v-if="item.meta" class="bar-meta"> · {{ item.meta }}</span>
        </span>
      </div>
      <div class="bar-track">
        <span class="bar-fill" :style="{ width: percent(item.count) }" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from "vue";

const props = defineProps({
  items: { type: Array, default: () => [] },
  emptyText: { type: String, default: "--" },
});

const max = computed(() =>
  Math.max(1, ...props.items.map((item) => Number(item.count) || 0)),
);

const percent = (count) =>
  `${Math.max(3, ((Number(count) || 0) / max.value) * 100)}%`;
</script>

<style scoped>
.bar-row + .bar-row {
  margin-top: 14px;
}

.bar-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 6px;
}

.bar-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--stats-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bar-value {
  font-size: 12px;
  color: var(--stats-muted);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.bar-count {
  color: var(--stats-text);
  font-weight: 600;
}

.bar-meta {
  color: var(--stats-subtle);
}

.bar-track {
  height: 7px;
  border-radius: 999px;
  background: var(--stats-border);
  overflow: hidden;
}

.bar-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: rgb(var(--v-theme-primary));
  transition: width 0.25s ease;
}

.empty-line {
  padding: 40px 0;
  text-align: center;
  font-size: 14px;
  color: var(--stats-muted);
}
</style>
