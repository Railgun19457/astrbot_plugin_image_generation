<script setup>
import ConfigField from "../config/ConfigField.vue";
defineProps({ disabled: Boolean });
const value = defineModel();
</script>

<template>
  <ConfigField label="负面提示词" :disabled="disabled">
    <template v-if="!disabled && !value" #label-extra>
      <v-btn
        size="x-small"
        variant="text"
        color="primary"
        @click="value = value === '' ? null : ''"
      >
        {{ value === "" ? "恢复继承" : "忽略默认值" }}
      </v-btn>
    </template>
    <FormField
      kind="textarea"
      :model-value="value ?? ''"
      @update:model-value="value = $event?.trim() ? $event : null"
      :disabled="disabled"
      aria-label="负面提示词"
      :placeholder="
        disabled
          ? '当前模型不支持负面提示词'
          : value === ''
            ? '已忽略默认负面提示词'
            : '可选，填写希望避免的内容，留空继承默认值'
      "
      rows="2"
      auto-grow
      variant="outlined"
      hide-details
    />
  </ConfigField>
</template>
