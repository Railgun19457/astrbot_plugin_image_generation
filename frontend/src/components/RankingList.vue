<template>
  <div v-if="!items.length" class="empty-line">{{ emptyText }}</div>
  <ol v-else class="ranking-list" role="list">
    <li v-for="(item, index) in items" :key="item.name" class="ranking-row">
      <span class="ranking-position" aria-hidden="true">{{ index + 1 }}</span>
      <div class="ranking-detail">
        <div class="ranking-heading">
          <span class="ranking-name" :title="item.name">{{ item.name }}</span>
          <strong class="ranking-count">{{ numberFormat.format(item.count) }}</strong>
        </div>
        <div class="ranking-track" aria-hidden="true">
          <span
            v-if="item.count > 0"
            class="ranking-fill"
            :style="{ width: `${(item.count / maxCount) * 100}%` }"
          />
        </div>
        <div v-if="item.meta" class="ranking-meta">{{ item.meta }}</div>
      </div>
    </li>
  </ol>
</template>

<script setup>
import { computed } from "vue";

const props = defineProps({
  items: { type: Array, default: () => [] },
  emptyText: { type: String, default: "--" },
});

const numberFormat = new Intl.NumberFormat();
const maxCount = computed(() => Math.max(1, ...props.items.map((item) => item.count)));
</script>

<style scoped>
.ranking-list {
  --ranking-tone: var(--ranking-accent, rgb(var(--v-theme-primary)));

  display: grid;
  gap: 2px;
  list-style: none;
  margin: 0;
  padding: 0;
}

.ranking-row {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr);
  align-items: start;
  gap: 12px;
  padding: 11px 12px;
}

.ranking-row:nth-child(n + 3) {
  border-top: 1px solid var(--stats-border);
}

.ranking-row:first-child {
  border-radius: 12px;
  background: color-mix(in srgb, var(--ranking-tone) 9%, transparent);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--ranking-tone) 22%, transparent);
}

.ranking-position {
  display: grid;
  place-items: center;
  height: 28px;
  border-radius: 8px;
  background: var(--stats-border);
  color: var(--stats-muted);
  font-size: 12px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.ranking-row:first-child .ranking-position {
  background: color-mix(in srgb, var(--ranking-tone) 22%, transparent);
  color: var(--stats-text);
}

.ranking-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  min-height: 25px;
}

.ranking-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--stats-text);
  font-size: 14px;
  font-weight: 600;
}

.ranking-track {
  height: 5px;
  margin-top: 4px;
  overflow: hidden;
  border-radius: 999px;
  background: color-mix(in srgb, var(--ranking-tone) 15%, transparent);
}

.ranking-fill {
  display: block;
  min-width: 2px;
  height: 100%;
  border-radius: inherit;
  background: var(--ranking-tone);
  opacity: 0.68;
}

.ranking-row:first-child .ranking-fill {
  opacity: 1;
}

.ranking-meta {
  margin-top: 6px;
  color: var(--stats-subtle);
  font-size: 12px;
}

.ranking-count {
  flex: none;
  color: var(--stats-text);
  font-size: 16px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.empty-line {
  padding: 40px 0;
  text-align: center;
  font-size: 14px;
  color: var(--stats-muted);
}
</style>
