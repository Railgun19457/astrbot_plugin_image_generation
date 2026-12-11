<template>
  <div class="donut-wrap">
    <div v-if="!total" class="empty-line">{{ emptyText }}</div>
    <template v-else>
      <div class="donut-figure">
        <svg
          :width="size"
          :height="size"
          :viewBox="`0 0 ${size} ${size}`"
          :aria-label="`${totalLabel} ${total}`"
          role="img"
        >
          <path
            v-for="segment in segments"
            :key="segment.name"
            :d="segment.path"
            :fill="segment.color"
            class="donut-segment"
            :class="{ 'donut-segment--dim': activeSegment && activeSegment !== segment }"
            @pointerenter="hoveredName = segment.name"
            @pointerleave="hoveredName = ''"
          >
            <title>{{ segment.name }}: {{ segment.count }} ({{ segment.percent }})</title>
          </path>
        </svg>
        <div
          class="donut-center"
          :style="{ maxWidth: `${2 * innerRadius - 12}px` }"
          aria-hidden="true"
        >
          <div class="donut-total">{{ activeSegment?.count ?? total }}</div>
          <div class="donut-caption">{{ activeSegment?.name ?? totalLabel }}</div>
        </div>
      </div>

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
            <span class="legend-percent">{{ segment.percent }}</span>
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
  "#3286d5",
  "#139c87",
  "#d6942d",
  "#e07858",
  "#8466ca",
  "#7a9c54",
  "#be669b",
  "#499cae",
  "#a98669",
  "#78879e",
];

const hoveredName = ref("");

const center = computed(() => props.size / 2);
const outerRadius = computed(() => center.value - 4);
const innerRadius = computed(() => outerRadius.value - props.thickness);

const visibleItems = computed(() =>
  props.items
    .map((item) => ({ ...item, count: Number(item.count) }))
    .filter(({ count }) => Number.isFinite(count) && count > 0),
);
const total = computed(() =>
  visibleItems.value.reduce((sum, { count }) => sum + count, 0),
);

const segments = computed(() => {
  let precedingCount = 0;
  return visibleItems.value.map((item, index) => {
    const start = precedingCount / total.value;
    precedingCount += item.count;
    const end = precedingCount / total.value;
    const percent = Math.round((item.count / total.value) * 1000) / 10;
    return {
      name: item.name,
      count: item.count,
      color: item.color || PALETTE[index % PALETTE.length],
      path: sectorPath(start, end),
      percent: percent === 0 ? "<0.1%" : `${percent}%`,
    };
  });
});

const activeSegment = computed(
  () => segments.value.find((item) => item.name === hoveredName.value) || null,
);

function sectorPath(start, end) {
  const outer = outerRadius.value;
  const inner = innerRadius.value;
  const point = (radius, turn) => {
    const angle = ((turn % 1) - 0.25) * 2 * Math.PI;
    return `${center.value + radius * Math.cos(angle)} ${center.value + radius * Math.sin(angle)}`;
  };
  const outerStart = point(outer, start);
  const innerStart = point(inner, start);

  // SVG arcs with coincident endpoints are empty. Use two arcs for a full ring.
  if (start === 0 && end === 1) {
    return [
      `M ${outerStart} A ${outer} ${outer} 0 0 1 ${point(outer, 0.5)}`,
      `A ${outer} ${outer} 0 0 1 ${outerStart} Z`,
      `M ${innerStart} A ${inner} ${inner} 0 0 0 ${point(inner, 0.5)}`,
      `A ${inner} ${inner} 0 0 0 ${innerStart} Z`,
    ].join(" ");
  }

  const largeArc = end - start > 0.5 ? 1 : 0;
  return [
    `M ${outerStart} A ${outer} ${outer} 0 ${largeArc} 1 ${point(outer, end)}`,
    `L ${point(inner, end)} A ${inner} ${inner} 0 ${largeArc} 0 ${innerStart} Z`,
  ].join(" ");
}
</script>

<style scoped>
.donut-wrap {
  display: flex;
  align-items: center;
  gap: 16px 24px;
  flex-wrap: wrap;
}

.donut-figure {
  display: grid;
  flex: none;
  margin-inline: auto;
  place-items: center;
}

.donut-figure > * {
  grid-area: 1 / 1;
}

.donut-center {
  pointer-events: none;
  text-align: center;
}

.donut-segment {
  cursor: pointer;
  transition: opacity 0.16s ease;
}

.donut-segment--dim {
  opacity: 0.62;
}

.donut-total {
  color: var(--stats-text);
  font-size: 22px;
  font-weight: 700;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
}

.donut-caption {
  color: var(--stats-subtle);
  font-size: 11px;
  font-weight: 500;
  margin-top: 3px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.donut-legend {
  list-style: none;
  margin: 0;
  padding: 0;
  flex: 1 1 160px;
  min-width: min(160px, 100%);
}

.donut-legend__item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 8px 6px;
  font-size: 13px;
  transition: background-color 0.15s ease;
}

.donut-legend__item + .donut-legend__item {
  border-top: 1px solid var(--stats-border);
}

.donut-legend__item--active {
  background: var(--stats-soft);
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
