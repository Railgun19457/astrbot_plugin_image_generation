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
          :loading="loading"
          :disabled="!keys.length"
          @click="toggle"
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
        <div v-if="saved(keys[index])" class="saved-key">
          <FormField
            kind="text-field"
            readonly
            autocomplete="off"
            hide-details
            :aria-label="'已保存密钥 ' + (index + 1)"
            :model-value="show ? revealed[keys[index]] : '••••••••••••••••'"
            :type="show ? 'text' : 'password'"
          />
          <v-btn variant="text" @click="keys[index] = ''">替换</v-btn>
        </div>
        <FormField
          v-else
          kind="text-field"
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
import { inject, ref, onBeforeUnmount } from "vue";
import { apiPost } from "../../api";
import HelpTip from "../common/HelpTip.vue";
import DeleteButton from "../common/DeleteButton.vue";
const props = defineProps({
  keys: { type: Array, required: true },
  providerId: String,
});
const show = ref(false);
const loading = ref(false);
const revealed = ref({});
const notify = inject("notify", () => {});
const saved = (key) => key.startsWith("••••:");
let disposed = false;
onBeforeUnmount(() => {
  disposed = true;
  revealed.value = {};
});
async function toggle() {
  if (show.value) {
    show.value = false;
    revealed.value = {};
    return;
  }
  const refs = props.keys.filter(saved);
  loading.value = true;
  try {
    const data = refs.length
      ? await apiPost("page/config/reveal-keys", { id: props.providerId, refs })
      : { keys: {} };
    if (disposed) return;
    if (!refs.every((ref) => typeof data.keys?.[ref] === "string"))
      throw Error("请刷新页面后重试");
    revealed.value = data.keys;
    show.value = true;
  } catch (error) {
    if (!disposed) notify(error.message || "无法显示密钥", "error");
  } finally {
    loading.value = false;
  }
}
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

.saved-key {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
}
.saved-key > :first-child {
  flex: 1;
  min-width: 0;
}
.key-index {
  min-width: 30px;
  font-size: 13px;
  font-weight: 600;
  color: var(--stats-muted);
  text-align: center;
}
</style>
