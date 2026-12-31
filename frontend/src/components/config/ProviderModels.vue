<template>
  <section class="stat-card panel-card">
    <div class="card-head compact">
      <div>
        <h3 class="section-title">
          接入模型
          <span class="count-tag">
            {{ (ids || []).length }}
          </span>
        </h3>
      </div>

      <div class="inline-actions">
        <v-btn
          color="primary"
          variant="tonal"
          rounded="lg"
          prepend-icon="$cloudDownload"
          :loading="remote.loading"
          :disabled="disabled"
          @click="emit('fetch')"
        >
          刷新模型
        </v-btn>
      </div>
    </div>

    <FormField
      kind="combobox"
      class="model-picker"
      aria-label="搜索或输入模型 ID"
      :model-value="ids"
      multiple
      chips
      closable-chips
      :items="remote.models.map((m) => m.id)"
      :return-object="false"
      :hide-selected="false"
      :delimiters="[',', '，']"
      placeholder="搜索或输入模型 ID"
      @update:model-value="setModels"
      @paste="pasteModels"
    >
      <template #item="{ props: option, item }"
        ><v-list-item
          v-bind="option"
          :subtitle="ids?.includes(item.value) ? '已接入' : undefined"
      /></template>
      <template #chip="{ props, item }"
        ><v-chip
          v-bind="props"
          :color="missing.includes(item.value) ? 'warning' : undefined"
          >{{ item.value
          }}{{ missing.includes(item.value) ? " · 远端未找到" : "" }}</v-chip
        ></template
      >
    </FormField>
    <v-alert v-if="remote.error" type="warning" variant="tonal" class="mt-3">{{
      remote.error
    }}</v-alert>
  </section>
</template>
<script setup>
import { computed } from "vue";
import { modelIds, selectModels } from "../../composables/providers.mjs";
const props = defineProps({
  form: Object,
  remote: Object,
  missing: Array,
  disabled: Boolean,
});
const emit = defineEmits(["fetch"]);
const ids = computed(() => modelIds(props.form));
function setModels(values) {
  selectModels(props.form, values);
}
function pasteModels(event) {
  const text = event.clipboardData.getData("text");
  if (!/[,，\n]/.test(text)) return;
  event.preventDefault();
  setModels([...ids.value, text]);
}
</script>
<style scoped>
.model-picker :deep(.v-field__input) {
  max-height: 220px;
  overflow: auto;
}
.model-picker :deep(.v-chip__content) {
  overflow: hidden;
  display: block;
  text-overflow: ellipsis;
}
</style>
