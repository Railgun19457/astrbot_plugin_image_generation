<template>
  <v-dialog :model-value="open" max-width="840" persistent scrollable>
    <v-card class="ig-dialog-card">
      <div class="ig-dialog-head">
        <div>
          <h3 class="ig-dialog-title">合并配置修改</h3>
          <p class="ig-dialog-subtitle">
            无冲突的修改会自动合并。请选择每处冲突要保留的版本，列表结构变化时整组选择。
          </p>
        </div>
      </div>
      <v-card-text class="ig-dialog-body">
        <v-alert v-if="!rows.length" type="info" variant="tonal"
          >其他人修改了同一分区的不同字段，可以合并保存。</v-alert
        >
        <section v-for="row in rows" :key="row.code" class="mb-4">
          <strong>{{ row.label }}</strong>
          <p class="section-subtitle">原值 {{ row.before }}</p>
          <v-radio-group
            v-model="choices[row.code]"
            hide-details
            color="primary"
          >
            <v-radio value="live" :label="'服务器版本 · ' + row.current" />
            <v-radio value="mine" :label="'我的草稿 · ' + row.draft" />
          </v-radio-group>
        </section>
      </v-card-text>
      <v-card-actions class="ig-dialog-actions flex-wrap">
        <v-btn @click="finish('reload')">放弃修改并重新加载</v-btn>
        <v-spacer /><v-btn @click="finish(null)">返回编辑</v-btn>
        <v-btn
          color="primary"
          variant="flat"
          :disabled="rows.some((r) => !choices[r.code])"
          @click="finish(choices)"
          >合并并保存</v-btn
        >
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
<script setup>
import { ref } from "vue";
const choices = ref({}),
  rows = ref([]),
  open = ref(false);
let resolve;
function ask(items) {
  rows.value = items;
  choices.value = {};
  open.value = true;
  return new Promise((done) => {
    resolve = done;
  });
}
function finish(value) {
  open.value = false;
  resolve(value);
}
defineExpose({ ask });
</script>
<style scoped>
section {
  overflow-wrap: anywhere;
}
</style>
