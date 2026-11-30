<template>
  <div class="donut-wrap">
    <div v-if="!total" class="empty-line">{{ emptyText }}</div>
    <template v-else>
      <svg
        :width="size"
        :height="size"
        :viewBox="`0 0 ${size} ${size}`"
        class="donut-svg"
        role="img"
      >
        <circle
          :cx="center"
          :cy="center"
          :r="radius"
          fill="none"
          :stroke-width="thickness"
          class="donut-track"
        />
        <circle
          v-for="segment in segments"
          :key="segment.name"
          :cx="center"
          :cy="center"
          :r="radius"
          fill="none"
          :stroke="segment.color"
          :stroke-width="hoveredName === segment.name ? thickness + 2 : thickness"
          :stroke-dasharray="`${segment.length} ${circumference - segment.length}`"
          :stroke-dashoffset="segment.offset"
          :transform="`rotate(-90 ${center} ${center})`"
          class="donut-segment"
          :class="{ 'donut-segment--dim': hoveredName && hoveredName !== segment.name }"
          @pointerenter="hoveredName = segment.name"
          @pointerleave="hoveredName = ''"
        >
          <title>{{ segment.name }}: {{ segment.count }} ({{ segment.percent }}%)</title>
        </circle>
        <text :x="center" :y="center - 2" text-anchor="middle" class="donut-total">
          {{ activeSegment ? activeSegment.count : total }}
        </text>
        <text :x="center" :y="center + 16" text-anchor="middle" class="donut-caption">
          {{ activeSegment ? activeSegment.name : totalLabel }}
        </text>
      </svg>

      <ul class="donut-legend">
        <li
          v-for="segment in segments"
          :key="segment.name"
          class="donut-legend__item"
          :class="{ 'donut-legend__item--active': hoveredName === segment.name }"
          @pointerenter="hoveredName = segment.name"
          @pointerleave="hoveredName = ''"
        >
          <span class="legend-dot" :style="{ background: segment.color }" />
          <span class="legend-name" :title="segment.name">{{ segment.name }}</span>
          <span class="legend-value">
            <strong>{{ segment.count }}</strong>
            <span class="legend-percent">{{ segment.percent }}%</span>
          </span>
        </li>
      </ul>
    </template>
  </div>
</template>

<script setup>
import { computed, ref } from "vue";

const props = defineProps({
  items: { type: Array, default: () => [] },
  size: { type: Number, default: 152 },
  thickness: { type: Number, default: 18 },
  totalLabel: { type: String, default: "总计" },
  emptyText: { type: String, default: "--" },
});

const PALETTE = [
  "rgb(var(--v-theme-primary))",
  "rgb(var(--v-theme-success))",
  "rgb(var(--v-theme-warning))",
  "rgb(var(--v-theme-error))",
  "rgb(var(--v-theme-info))",
  "rgb(var(--v-theme-secondary))",
  "rgba(var(--v-theme-on-surface), 0.45)",
];

const hoveredName = ref("");

const center = computed(() => props.size / 2);
const radius = computed(() => props.size / 2 - props.thickness / 2 - 4);
const circumference = computed(() => 2 * Math.PI * radius.value);

const total = computed(() =>
  props.items.reduce((sum, item) => sum + (Number(item.count) || 0), 0),
);

const segments = computed(() => {
  let accumulated = 0;
  return props.items
    .filter((item) => Number(item.count) > 0)
    .map((item, index) => {
      const count = Number(item.count) || 0;
      const length = (count / total.value) * circumference.value;
      const segment = {
        name: item.name,
        count,
        color: item.color || PALETTE[index % PALETTE.length],
        length,
        offset: -accumulated,
        percent: Math.round((count / total.value) * 1000) / 10,
      };
      accumulated += length;
      return segment;
    });
});

const activeSegment = computed(
  () => segments.value.find((item) => item.name === hoveredName.value) || null,
);
</script>

<style scoped>
.donut-wrap {
  display: flex;
  align-items: center;
  gap: 24px;
  flex-wrap: wrap;
}

.donut-svg {
  flex: none;
  overflow: visible;
}

.donut-track {
  stroke: var(--stats-border);
}

.donut-segment {
  cursor: pointer;
  transition:
    stroke-dasharray 0.3s ease,
    stroke-width 0.16s ease,
    opacity 0.16s ease;
}

.donut-segment--dim {
  opacity: 0.38;
}

.donut-total {
  fill: var(--stats-text);
  font-size: 22px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.donut-caption {
  fill: var(--stats-subtle);
  font-size: 11px;
  font-weight: 500;
}

.donut-legend {
  list-style: none;
  margin: 0;
  padding: 0;
  flex: 1 1 160px;
  min-width: 160px;
}

.donut-legend__item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 8px 6px;
  border-bottom: 1px solid var(--stats-border);
  font-size: 13px;
  border-radius: 8px;
  transition: background-color 0.15s ease;
}

.donut-legend__item:last-child {
  border-bottom: 0;
}

.donut-legend__item--active {
  background: rgba(var(--v-theme-on-surface), 0.04);
}

.legend-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  flex: none;
}

.legend-name {
  flex: 1;
  color: var(--stats-text);
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.legend-value {
  color: var(--stats-text);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.legend-value strong {
  font-weight: 600;
}

.legend-percent {
  color: var(--stats-subtle);
  font-size: 12px;
  margin-left: 6px;
}

.empty-line {
  padding: 48px 0;
  width: 100%;
  text-align: center;
  font-size: 14px;
  color: var(--stats-muted);
}
</style>
