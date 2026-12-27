<template>
  <div class="empty-state centered" role="status">
    <v-progress-circular v-if="loading" indeterminate color="primary" size="24" width="2" />
    <v-icon v-else :icon="filtered ? '$search' : icon" size="25" />
    <span>{{loading ? "加载中" : filtered ? "没有符合筛选条件的结果" : text}}</span>
    <slot v-if="!loading" />
  </div>
</template>
<script setup>
defineProps({
  icon:{type:String,default:"$list"},loading:Boolean,filtered:Boolean,text:String,
});
</script>
<style scoped>
.empty-state.centered{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;padding:32px 12px;color:var(--stats-muted);font-size:14px}
</style>
