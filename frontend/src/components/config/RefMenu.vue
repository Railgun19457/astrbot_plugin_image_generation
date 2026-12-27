<template>
  <v-menu v-if="items.length">
    <template #activator="{ props: menuProps }">
      <v-btn
        v-bind="menuProps"
        size="small"
        variant="tonal"
        prepend-icon="$layers"
      >
        {{ items.length }} 处引用
      </v-btn>
    </template>
    <v-list density="compact">
      <v-list-item
        v-for="(item, index) in items"
        :key="index"
        :title="item.label"
        @click="$emit('jump', item.page)"
      />
    </v-list>
  </v-menu>
</template>

<script setup>
defineProps({ items: { type: Array, default: () => [] } });
defineEmits(["jump"]);
</script>
