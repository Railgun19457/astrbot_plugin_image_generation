<template>
  <section class="stat-card overview-card">
    <div v-if="icon" class="card-icon" aria-hidden="true">
      <v-icon size="88" :icon="icon" />
    </div>
    <div class="card-label">{{ label }}</div>
    <div class="card-value">
      <span>{{ value }}</span>
      <span v-if="unit" class="card-unit">{{ unit }}</span>
    </div>
    <div v-if="meta" class="card-note">{{ meta }}</div>
  </section>
</template>

<script setup>
defineProps({
  label: { type: String, default: "" },
  value: { type: [String, Number], default: "--" },
  unit: { type: String, default: "" },
  meta: { type: String, default: "" },
  icon: { type: String, default: "$dashboard" },
});
</script>

<style scoped>
.card-unit {
  font-size: 14px;
  font-weight: 500;
  color: var(--stats-subtle);
  margin-left: 5px;
  letter-spacing: 0;
}
</style>
