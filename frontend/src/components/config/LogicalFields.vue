<template>
  <div class="cfg-grid">
    <FormField kind="text-field"
      :model-value="row.display_name"
      label="显示名称"
      @update:model-value="set('display_name', $event)"
    />
    <FormField kind="text-field"
      :model-value="row.description"
      label="用途描述"
      @update:model-value="set('description', $event)"
    />
    <FormField kind="combobox"
      v-for="(label, key) in lists"
      :key="key"
      :model-value="row[key] || []"
      :label="label"
      multiple
      chips
      closable-chips
      @update:model-value="set(key, $event)"
    />
    <FormField kind="select"
      v-for="(label, key) in flags"
      :key="key"
      :label="label"
      :model-value="row[key] ?? 'inherit'"
      :items="choices"
      @update:model-value="set(key, $event)"
    />
    <FormField kind="select"
      label="参考图"
      :model-value="row.references || 'inherit'"
      :items="refs"
      @update:model-value="set('references', $event)"
    />
    <FormField kind="text-field"
      v-for="(label, key) in limits"
      :key="key"
      :label="label"
      type="number"
      min="0"
      :model-value="row[key]"
      @update:model-value="set(key, $event === '' ? '' : Number($event))"
    />
  </div>
</template>
<script setup>
const props = defineProps({ row: Object });
const emit = defineEmits(["update"]);
const lists = {
  aliases: "别名",
  tags: "自动选模标签",
  aspect_ratios: "宽高比",
  resolutions: "分辨率",
  sizes: "原生尺寸",
};
const flags = {
  selectable: "允许主动指定",
  auto_select: "参与自动选模",
  text_to_image: "文生图",
  edit: "编辑",
  gif: "GIF",
};
const choices = [
  { title: "继承", value: "inherit" },
  { title: "开启", value: true },
  { title: "关闭", value: false },
];
const refs = [
  choices[0],
  { title: "不支持", value: "none" },
  { title: "可选", value: "optional" },
  { title: "必需", value: "required" },
];
const limits = { min_refs: "最少参考图", max_refs: "最多参考图" };
function set(key, value) {
  const next = { ...props.row };
  if (
    value == null ||
    value === "" ||
    (value === "inherit" && (key in flags || key === "references")) ||
    (Array.isArray(value) && !value.length)
  )
    delete next[key];
  else next[key] = value;
  emit("update", next);
}
</script>
