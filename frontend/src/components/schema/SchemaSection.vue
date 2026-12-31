<script setup>
defineProps({ section: Object });
</script>
<template>
  <details v-if="section.collapsed" class="stat-card panel-card">
    <summary class="section-title">{{ section.title }}</summary>
    <div class="editor-stack mt-4"><slot /></div>
  </details>
  <section v-else class="stat-card panel-card">
    <h3 class="section-title mb-4">{{ section.title }}</h3>
    <div class="editor-stack"><slot /></div>
  </section>
</template>
<style scoped>
summary {
  cursor: pointer;
}
</style>
