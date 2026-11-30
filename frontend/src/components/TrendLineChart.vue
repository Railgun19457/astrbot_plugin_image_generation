<template>
  <div ref="container" class="line-chart">
    <div v-if="!points.length" class="empty-line">{{ emptyText }}</div>
    <template v-else-if="width > 0">
      <svg
        :width="width"
        :height="height"
        class="line-chart__svg"
        role="img"
        @pointermove="onPointerMove"
        @pointerleave="activeIndex = -1"
      >
        <defs>
          <linearGradient :id="areaGradId" x1="0" y1="0" x2="0" y2="1">
            <stop
              offset="0%"
              stop-color="rgb(var(--v-theme-primary))"
              stop-opacity="0.22"
            />
            <stop
              offset="100%"
              stop-color="rgb(var(--v-theme-primary))"
              stop-opacity="0.01"
            />
          </linearGradient>
        </defs>

        <g class="grid">
          <template v-for="line in gridLines" :key="line.y">
            <line
              :x1="pad.left"
              :x2="width - pad.right"
              :y1="line.y"
              :y2="line.y"
              class="grid-line"
            />
            <text
              :x="pad.left - 8"
              :y="line.y + 4"
              text-anchor="end"
              class="axis-text"
            >
              {{ line.value }}
            </text>
          </template>
        </g>

        <path :d="areaPath" :fill="`url(#${areaGradId})`" />
        <path :d="linePath" class="line" />

        <line
          v-if="activePoint"
          :x1="activePoint.x"
          :x2="activePoint.x"
          :y1="pad.top"
          :y2="baseline"
          class="crosshair"
        />

        <template v-for="(point, index) in plotted" :key="point.key">
          <circle
            v-if="showDot(index)"
            :cx="point.x"
            :cy="point.y"
            :r="activeIndex === index ? 5 : 3"
            class="dot"
            :class="{ 'dot--active': activeIndex === index }"
          />
          <text
            v-if="showLabel(index)"
            :x="point.x"
            :y="height - 8"
            :text-anchor="labelAnchor(index)"
            class="axis-text"
          >
            {{ point.label }}
          </text>
        </template>
      </svg>

      <div v-if="activePoint" class="chart-tooltip" :style="tooltipStyle">
        <div class="chart-tooltip__date">{{ activePoint.label }}</div>
        <div class="chart-tooltip__row">
          <span class="tooltip-dot" />
          <span class="chart-tooltip__label">{{ valueLabel }}</span>
          <strong class="chart-tooltip__val">{{ activePoint.count ?? 0 }}</strong>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";

let uidCounter = 0;

const props = defineProps({
  points: { type: Array, default: () => [] },
  height: { type: Number, default: 240 },
  emptyText: { type: String, default: "--" },
  valueLabel: { type: String, default: "任务数" },
});

uidCounter += 1;
const areaGradId = `trend-area-grad-${uidCounter}`;

const container = ref(null);
const width = ref(0);
const activeIndex = ref(-1);

const pad = { top: 18, right: 16, bottom: 28, left: 42 };

let observer = null;

// ResizeObserver notifications are throttled while the page/tab is hidden, so
// the width is also measured synchronously on mount and on window resize.
function measure() {
  const element = container.value;
  if (!element) {
    return;
  }
  const next = element.clientWidth || element.getBoundingClientRect().width;
  if (next > 0) {
    width.value = Math.floor(next);
  }
}

onMounted(() => {
  measure();
  nextTick(measure);
  window.requestAnimationFrame?.(measure);
  window.addEventListener("resize", measure);
  if (container.value && typeof ResizeObserver !== "undefined") {
    observer = new ResizeObserver(measure);
    observer.observe(container.value);
  }
});

onBeforeUnmount(() => {
  observer?.disconnect();
  observer = null;
  window.removeEventListener("resize", measure);
});

const niceMax = computed(() => {
  const max = Math.max(1, ...props.points.map((p) => Number(p.count) || 0));
  const magnitude = 10 ** Math.floor(Math.log10(max));
  const step = [1, 2, 5, 10].find((m) => max / (magnitude * m) <= 1) || 10;
  return magnitude * step;
});

const innerWidth = computed(() => Math.max(1, width.value - pad.left - pad.right));
const innerHeight = computed(() => Math.max(1, props.height - pad.top - pad.bottom));
const baseline = computed(() => pad.top + innerHeight.value);

const xAt = (index) => {
  if (props.points.length <= 1) {
    return pad.left + innerWidth.value / 2;
  }
  return pad.left + (innerWidth.value * index) / (props.points.length - 1);
};

const yAt = (count) =>
  pad.top + innerHeight.value * (1 - (Number(count) || 0) / niceMax.value);

const plotted = computed(() =>
  props.points.map((point, index) => ({
    ...point,
    x: xAt(index),
    y: yAt(point.count),
  })),
);

const activePoint = computed(() =>
  activeIndex.value >= 0 ? plotted.value[activeIndex.value] || null : null,
);

const linePath = computed(() => {
  const points = plotted.value;
  if (!points.length) {
    return "";
  }
  if (points.length === 1) {
    return `M${points[0].x},${points[0].y}`;
  }
  // Catmull-Rom -> cubic Bezier keeps the curve smooth without overshooting
  // below the chart baseline.
  const tension = 0.18;
  const base = baseline.value;
  const clampY = (value) => Math.min(base, Math.max(pad.top, value));
  let path = `M${points[0].x},${points[0].y}`;
  for (let index = 0; index < points.length - 1; index += 1) {
    const p0 = points[index - 1] || points[index];
    const p1 = points[index];
    const p2 = points[index + 1];
    const p3 = points[index + 2] || p2;
    const cp1x = p1.x + (p2.x - p0.x) * tension;
    const cp1y = clampY(p1.y + (p2.y - p0.y) * tension);
    const cp2x = p2.x - (p3.x - p1.x) * tension;
    const cp2y = clampY(p2.y - (p3.y - p1.y) * tension);
    path += ` C${cp1x},${cp1y} ${cp2x},${cp2y} ${p2.x},${p2.y}`;
  }
  return path;
});

const areaPath = computed(() => {
  if (!plotted.value.length) {
    return "";
  }
  const first = plotted.value[0];
  const last = plotted.value[plotted.value.length - 1];
  return `${linePath.value} L${last.x},${baseline.value} L${first.x},${baseline.value} Z`;
});

const gridLines = computed(() => {
  const segments = 4;
  return Array.from({ length: segments + 1 }, (_, index) => {
    const value = (niceMax.value / segments) * (segments - index);
    return {
      value: Math.round(value * 10) / 10,
      y: pad.top + (innerHeight.value / segments) * index,
    };
  });
});

const labelStep = computed(() =>
  Math.max(
    1,
    Math.ceil(props.points.length / Math.max(2, Math.floor(innerWidth.value / 72))),
  ),
);

const showLabel = (index) =>
  index % labelStep.value === 0 || index === props.points.length - 1;

const labelAnchor = (index) => {
  if (props.points.length <= 1) {
    return "middle";
  }
  if (index === 0) {
    return "start";
  }
  if (index === props.points.length - 1) {
    return "end";
  }
  return "middle";
};

const showDot = (index) =>
  activeIndex.value === index ||
  index === plotted.value.length - 1 ||
  plotted.value.length <= 32;

const tooltipStyle = computed(() => {
  if (!activePoint.value) {
    return {};
  }
  const flipLeft = activePoint.value.x > width.value * 0.68;
  const left = flipLeft
    ? Math.max(8, activePoint.value.x - 156)
    : Math.min(Math.max(8, width.value - 160), activePoint.value.x + 14);
  const top = Math.max(8, Math.min(props.height - 76, activePoint.value.y - 24));
  return {
    left: `${left}px`,
    top: `${top}px`,
  };
});

function onPointerMove(event) {
  if (!plotted.value.length) {
    return;
  }
  const rect = event.currentTarget.getBoundingClientRect();
  const localX = event.clientX - rect.left;
  let nearest = -1;
  let bestDist = Infinity;
  for (let index = 0; index < plotted.value.length; index += 1) {
    const dist = Math.abs(plotted.value[index].x - localX);
    if (dist < bestDist) {
      bestDist = dist;
      nearest = index;
    }
  }
  activeIndex.value = nearest;
}
</script>

<style scoped>
.line-chart {
  position: relative;
  width: 100%;
  min-height: 160px;
}

.line-chart__svg {
  display: block;
  overflow: visible;
  touch-action: pan-y;
}

.grid-line {
  stroke: var(--stats-border);
  stroke-width: 1;
}

.axis-text {
  fill: var(--stats-subtle);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.line {
  fill: none;
  stroke: rgb(var(--v-theme-primary));
  stroke-width: 2.4;
  stroke-linejoin: round;
  stroke-linecap: round;
}

.crosshair {
  stroke: var(--stats-border-strong);
  stroke-width: 1;
  stroke-dasharray: 4 3;
}

.dot {
  fill: rgb(var(--v-theme-primary));
  stroke: var(--stats-card);
  stroke-width: 1.6;
  transition: r 0.12s ease;
}

.dot--active {
  stroke-width: 2.2;
}

.chart-tooltip {
  position: absolute;
  pointer-events: none;
  min-width: 140px;
  padding: 9px 12px;
  border-radius: 10px;
  background: var(--stats-surface);
  border: 1px solid var(--stats-border);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
  font-size: 12px;
  z-index: 5;
}

.chart-tooltip__date {
  font-weight: 600;
  color: var(--stats-text);
  margin-bottom: 5px;
  font-variant-numeric: tabular-nums;
}

.chart-tooltip__row {
  display: flex;
  align-items: center;
  gap: 6px;
  line-height: 1.5;
}

.tooltip-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: rgb(var(--v-theme-primary));
  flex: none;
}

.chart-tooltip__label {
  color: var(--stats-muted);
  flex: 1 1 auto;
}

.chart-tooltip__val {
  color: var(--stats-text);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.empty-line {
  padding: 64px 0;
  text-align: center;
  font-size: 14px;
  color: var(--stats-muted);
}
</style>
