<template>
  <div class="mb-4">
    <v-switch
      :model-value="!!modelValue.excluded"
      @update:model-value="update({ excluded: $event })"
      label="排除此项，不生成自动指令"
      color="primary" density="compact" hide-details
    />
    <FormField
      v-if="!modelValue.excluded"
      kind="combobox" label="自动指令别名（按回车添加，不带 /）"
      multiple chips closable-chips hide-details
      :placeholder="name ? '留空使用 /' + name : '留空跟随名称'"
      :model-value="modelValue.aliases || []"
      @update:model-value="update({ aliases: $event || [] })"
    />
    <p v-if="modelAliases.length && !modelValue.excluded" class="text-caption mt-2">
      同步模型别名（请在模型管理中修改）：{{ modelAliases.join("、") }}
    </p>
    <p class="text-caption mt-2">
      {{ !enabled ? '该类总开关已关闭，可在「指令与 LLM 工具 → 快捷指令」开启。'
        : modelValue.excluded ? '不影响手动配置的快捷指令。'
        : '保存后尝试启用：' + preview }}
    </p>
  </div>
</template>
<script setup>
import { computed } from "vue";
const props = defineProps({
  name: String,
  modelAliases: { type: Array, default: () => [] },
  enabled: Boolean,
  modelValue: { type: Object, default: () => ({}) },
});
const preview = computed(() => {
  const names = props.modelValue.aliases?.length ? props.modelValue.aliases : [props.name || "名称"];
  const unique = new Map();
  for (const alias of [...names, ...props.modelAliases]) {
    const key = alias.trim().toLowerCase();
    if (!unique.has(key)) unique.set(key, "/" + alias.trim());
  }
  return [...unique.values()].join("、");
});
const emit = defineEmits(["update:modelValue"]);
function update(patch) {
  emit("update:modelValue", { ...props.modelValue, ...patch });
}
</script>
