<template>
  <div class="empty-block">
    <v-icon :icon="icon" size="34" />
    <span>{{ filtered ? "没有匹配的结果" : text }}</span>
  </div>
</template>

<script setup>
defineProps({
  icon: { type: String, required: true },
  text: { type: String, required: true },
  filtered: Boolean,
});
</script>

<style scoped>
.empty-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 40px 16px;
  color: var(--stats-muted);
  text-align: center;
}
</style>
