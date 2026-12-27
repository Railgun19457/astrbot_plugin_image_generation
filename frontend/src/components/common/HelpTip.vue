<template>
  <v-tooltip
    :text="text"
    max-width="340"
    open-on-click
    open-on-focus
    :open-delay="180"
  >
    <template #activator="{ props }">
      <v-btn
        v-bind="props"
        icon="$help"
        variant="text"
        size="x-small"
        color="secondary"
        :aria-label="text"
        @click.stop
      />
    </template>
  </v-tooltip>
</template>
<script setup>
defineProps({ text: { type: String, required: true } });
</script>
