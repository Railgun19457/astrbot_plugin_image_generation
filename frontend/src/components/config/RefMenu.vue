<template><v-menu v-if="items.length"><template #activator="{props}"><v-btn v-bind="props" variant="text" size="small">{{items.length}} 处引用</v-btn></template>
<v-list density="compact"><v-list-item v-for="(item,i) in items" :key="i" :title="item.label" @click="$emit('jump',item.page)"/></v-list></v-menu></template>
<script setup>defineProps({items:Array});defineEmits(['jump'])</script>