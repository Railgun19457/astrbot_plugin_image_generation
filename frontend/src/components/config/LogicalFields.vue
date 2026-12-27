<template>
  <div>
    <FormField
      v-if="override"
      kind="select"
      label="添加覆盖项"
      :items="available"
      :model-value="null"
      placeholder="选择需要单独设置的属性"
      @update:model-value="addOverride"
      class="mb-4"
    />
    <div v-for="section in sections" :key="section.title">
      <h4 v-if="section.title" class="my-4">{{ section.title }}</h4>
      <div class="cfg-grid">
        <div
          v-for="k in section.fields"
          :key="k"
          class="d-flex align-center ga-2"
        >
          <div
            v-if="k in flags"
            class="d-flex align-center justify-space-between flex-grow-1 ga-2"
          >
            <span>{{ labels[k] }}</span
            ><v-switch
              class="flex-grow-0"
              hide-details
              :aria-label="labels[k]"
              :model-value="row[k] ?? defaults[k] ?? false"
              @update:model-value="set(k, $event)"
            />
          </div>
          <FormField
            v-else-if="lists.includes(k)"
            kind="combobox"
            :label="labels[k]"
            multiple
            chips
            closable-chips
            :model-value="row[k] || []"
            @update:model-value="set(k, $event)"
          />
          <FormField
            v-else-if="choices[k]"
            kind="select"
            :items="choices[k]"
            :label="labels[k]"
            :model-value="row[k] ?? defaults[k]"
            @update:model-value="set(k, $event)"
          />
          <FormField
            v-else
            kind="text-field"
            :label="labels[k]"
            :type="limits.includes(k) ? 'number' : 'text'"
            min="0"
            :model-value="row[k]"
            @update:model-value="
              set(
                k,
                $event !== '' && limits.includes(k) ? Number($event) : $event,
              )
            "
          />
          <v-btn
            v-if="override"
            variant="text"
            size="small"
            icon="$close"
            :aria-label="'移除' + labels[k]"
            @click="
              extra.delete(k);
              set(k, null);
            "
          />
        </div>
      </div>
    </div>
    <v-btn
      v-if="
        !override &&
        sections.some((s) => s.fields.some((k) => Object.hasOwn(row, k)))
      "
      class="mt-4"
      variant="text"
      @click="restore"
      >恢复本页默认值</v-btn
    >
  </div>
</template>
<script setup>
import { computed, reactive } from "vue";
const props = defineProps({
  row: Object,
  page: String,
  defaults: { type: Object, default: () => ({}) },
  override: Boolean,
});
const emit = defineEmits(["update"]);
const extra = reactive(new Set());
const flags = {
  selectable: "允许主动指定",
  auto_select: "参与自动路由",
  text_to_image: "文生图",
  edit: "图片编辑",
  gif: "GIF 生成",
};
const labels = {
  ...flags,
  display_name: "显示名称",
  description: "用途描述",
  tags: "自动路由标签",
  aliases: "模型别名",
  references: "参考图",
  min_refs: "最少参考图",
  max_refs: "最多参考图",
  aspect_ratios: "宽高比",
  resolutions: "分辨率",
  sizes: "像素尺寸",
  default_size: "默认像素尺寸",
  size_policy: "尺寸策略",
};
const lists = ["aliases", "tags", "aspect_ratios", "resolutions", "sizes"];
const limits = ["min_refs", "max_refs"];
const choices = {
  references: [
    { title: "不支持", value: "none" },
    { title: "可选", value: "optional" },
    { title: "必需", value: "required" },
  ],
  size_policy: [
    { title: "自动匹配", value: "nearest" },
    { title: "严格校验", value: "strict" },
    { title: "固定尺寸", value: "fixed" },
  ],
};
const groups = [
  {
    title: "",
    fields: [
      "display_name",
      "description",
      "aliases",
      "tags",
      "selectable",
      "auto_select",
    ],
  },
  { title: "", fields: ["text_to_image", "gif", "references", "edit"] },
  { title: "参考图限制", fields: limits },
  {
    title: "尺寸与分辨率",
    fields: [
      "aspect_ratios",
      "resolutions",
      "sizes",
      "default_size",
      "size_policy",
    ],
  },
];
const active = (k) => Object.hasOwn(props.row, k) || extra.has(k);
const available = computed(() =>
  Object.keys(labels)
    .filter((k) => !active(k))
    .map((value) => ({ value, title: labels[value] })),
);
const sections = computed(() =>
  props.override
    ? [{ title: "", fields: Object.keys(labels).filter(active) }]
    : props.page === "basic"
      ? groups.slice(0, 1)
      : groups
          .slice(1)
          .filter(
            (g) =>
              g.fields !== limits ||
              (props.row.references ?? props.defaults.references) !== "none",
          ),
);
function restore() {
  const next = { ...props.row };
  for (const group of props.page === "basic"
    ? groups.slice(0, 1)
    : groups.slice(1))
    for (const k of group.fields) delete next[k];
  emit("update", next);
}
function addOverride(k) {
  extra.add(k);
  if (k in flags) set(k, props.defaults[k] ?? false);
}
function set(k, v) {
  const next = { ...props.row };
  if (v == null || v === "" || (Array.isArray(v) && !v.length)) delete next[k];
  else next[k] = v;
  if (k === "references" && v === "none") {
    delete next.min_refs;
    delete next.max_refs;
    next.edit = false;
    if (props.override) next.min_refs = 0;
  }
  if (
    k === "edit" &&
    v &&
    (next.references ?? props.defaults.references) === "none"
  )
    next.references = "optional";
  emit("update", next);
}
</script>
