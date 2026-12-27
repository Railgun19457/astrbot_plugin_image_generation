<template>
  <div class="stat-card save-bar">
    <span class="save-state" :class="{ pending: changes.length }" role="status">
      <v-icon v-if="!changes.length" icon="$check" size="17" />
      {{ changes.length ? "待保存 · " + changes.join("、") : "已同步" }}
    </span>
    <div class="save-actions">
      <v-btn
        variant="text"
        :disabled="!changes.length || busy"
        @click="reviewing = true"
        >查看更改</v-btn
      >
      <v-btn
        variant="text"
        :disabled="!changes.length || busy"
        @click="undo = true"
        >撤销</v-btn
      >
      <v-btn
        color="primary"
        variant="flat"
        prepend-icon="$save"
        :loading="busy"
        :disabled="!changes.length"
        @click="$emit('save')"
        >保存{{ scope }}</v-btn
      >
    </div>
    <v-dialog v-model="reviewing" max-width="480" scrollable>
      <v-card class="ig-dialog-card">
        <v-card-title>本次保存范围</v-card-title>
        <v-card-text>
          <v-list
            ><v-list-item v-for="name in changes" :key="name" :title="name"
          /></v-list>
          <slot />
        </v-card-text>
        <v-card-actions
          ><v-spacer /><v-btn @click="reviewing = false"
            >返回</v-btn
          ></v-card-actions
        >
      </v-card>
    </v-dialog>
    <v-dialog v-model="undo" max-width="420">
      <v-card class="ig-dialog-card">
        <v-card-title>撤销{{ scope }}修改？</v-card-title>
        <v-card-text
          >{{ changes.join("、") }} 将恢复至上次保存的状态。</v-card-text
        >
        <v-card-actions
          ><v-spacer /><v-btn @click="undo = false">取消</v-btn>
          <v-btn
            color="error"
            @click="
              undo = false;
              $emit('discard');
            "
            >撤销修改</v-btn
          >
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>
<script setup>
import { ref } from "vue";
defineProps({ scope: String, changes: Array, busy: Boolean });
defineEmits(["save", "discard"]);
const reviewing = ref(false),
  undo = ref(false);
</script>
<style scoped>
.save-bar,
.save-actions,
.save-state {
  display: flex;
  align-items: center;
  gap: 6px;
}
.save-bar {
  position: sticky;
  top: 10px;
  z-index: 5;
  justify-content: space-between;
  padding: 10px 16px;
  flex-wrap: wrap;
}
.save-state {
  font-size: 13px;
  color: rgb(var(--v-theme-primary));
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: block;
  max-width: 100%;
}
.pending {
  color: rgb(var(--v-theme-on-surface));
}
.save-actions {
  margin-left: auto;
}
@media (max-width: 600px) {
  .save-bar {
    top: 4px;
    padding: 8px;
  }
  .save-actions {
    gap: 0;
  }
  .save-state {
    max-width: 100%;
    text-overflow: ellipsis;
  }
  .save-actions :deep(.v-btn) {
    font-size: 13px;
  }
  .save-actions :deep(.v-btn) {
    padding-inline: 10px;
    min-width: 0;
  }
}
</style>
