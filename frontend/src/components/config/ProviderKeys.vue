<template>
  <section class="stat-card panel-card">
    <div class="card-head">
      <h3 class="section-title">
        API 密钥 <HelpTip text="请求失败时可按策略轮换多个密钥。" />
      </h3>
      <div class="inline-actions">
        <v-btn
          variant="text"
          :prepend-icon="show ? '$eyeOff' : '$eye'"
          @click="show = !show"
          >{{ show ? "隐藏" : "显示" }}</v-btn
        >
        <v-btn
          variant="tonal"
          color="primary"
          prepend-icon="$plus"
          @click="keys.push('')"
          >添加密钥</v-btn
        >
      </div>
    </div>
    <div v-if="!keys.length" class="empty-state">尚未添加密钥</div>
    <div class="keys-list">
      <div v-for="(_, index) in keys" :key="index" class="key-row">
        <span class="key-index">{{ index + 1 }}</span>
        <div v-if="keys[index].startsWith('••••:')" class="d-flex align-center justify-space-between">
          <span>已保存 · 保持不变</span>
          <v-btn variant="text" @click="keys[index]=''">替换</v-btn>
        </div>
        <FormField v-else kind="text-field"
          v-model="keys[index]"
          :aria-label="'密钥 ' + (index + 1)"
          :type="show ? 'text' : 'password'"
          autocomplete="off"
          placeholder="API Key / Access Token"
          hide-details
        />
        <DeleteButton label="移除密钥" @remove="keys.splice(index, 1)" />
      </div>
    </div>
  </section>
</template>
<script setup>
import { ref } from "vue";
import HelpTip from "../common/HelpTip.vue";
import DeleteButton from "../common/DeleteButton.vue";
defineProps({ keys: { type: Array, required: true } });
const show = ref(false);
</script>
<style scoped>
.keys-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.key-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.key-index {
  min-width: 30px;
  font-size: 13px;
  font-weight: 600;
  color: var(--stats-muted);
  text-align: center;
}
</style>
