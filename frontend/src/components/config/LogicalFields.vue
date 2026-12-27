<template>
  <div :class="{capabilities:!override&&page!=='basic'}">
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
      <p v-if="override&&!section.fields.length" class="text-medium-emphasis">使用模型默认配置</p>
<div :class="override?'':'cfg-grid'">
        <div
          v-for="k in section.fields"
          :key="k"
          :class="override?'override-row':'d-flex align-center ga-2'"
        >
          <template v-if="override"><strong>{{labels[k]}}</strong><span class="text-medium-emphasis">默认 · {{display(k,defaults[k])}}</span></template>
<div v-if="k in flags"
            class="switch-line d-flex align-center justify-space-between flex-grow-1 ga-2"
          >
            <span v-if="!override">{{ labels[k] }}</span
            ><v-switch
              class="flex-grow-0"
              color="primary"
              inset
              hide-details
              :aria-label="labels[k]"
              :model-value="enabled(k)"
              @update:model-value="set(k, $event)"
            />
          </div>
          <FormField
            v-else-if="lists.includes(k)"
            kind="combobox"
            :label="override?undefined:labels[k]" :aria-label="labels[k]"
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
            :label="override?undefined:labels[k]" :aria-label="labels[k]"
            :model-value="row[k] ?? defaults[k]"
            @update:model-value="set(k, $event)"
          />
          <FormField
            v-else
            kind="text-field"
            :label="override?undefined:labels[k]" :aria-label="labels[k]"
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
const flags={text_to_image:"文生图",references:"图生图",gif:"GIF 生成",supports_ratio:"支持宽高比",supports_resolution:"支持分辨率",supports_pixels:"支持像素尺寸",edit:"允许严格编辑"}
const labels={...flags,display_name:"显示名称",aliases:"模型简称",min_refs:"最少参考图",max_refs:"最多参考图",aspect_ratios:"允许的宽高比",resolutions:"允许的分辨率",sizes:"允许的像素尺寸",default_size:"默认像素尺寸",size_policy:"尺寸处理"}
const lists=["aliases","aspect_ratios","resolutions","sizes"]
const limits=["min_refs","max_refs"]
const choices={size_policy:[{title:"自动匹配",value:"nearest"},{title:"固定尺寸",value:"fixed"},{title:"严格校验",value:"strict"}]}
const groups=[
 {title:"",fields:["display_name","aliases"]},
 {title:"",fields:["text_to_image","references","gif"]},
 {title:"参考图数量",fields:limits},
 {title:"输出规格",fields:["supports_ratio","aspect_ratios","supports_resolution","resolutions","supports_pixels","sizes","default_size"]}
]
function enabled(k,v=props.row[k]??props.defaults[k]){
 return k==="references"?!!v&&v!=="none":!!v
}
function display(k,v){
 if(k in flags)return enabled(k,v)?"开启":"关闭"
 return choices[k]?.find(x=>x.value===v)?.title??(Array.isArray(v)?v.join("、"):v)??"未设置"
}
const support={aspect_ratios:"supports_ratio",resolutions:"supports_resolution",sizes:"supports_pixels",default_size:"supports_pixels"}
const overrides=Object.keys(labels).filter(k=>!["display_name","aliases"].includes(k))
const active = (k) => Object.hasOwn(props.row, k) || extra.has(k);
const available = computed(() =>
  overrides
    .filter((k) => !active(k))
    .map((value) => ({ value, title: labels[value] })),
);
const sections = computed(() =>
  props.override
    ? [{ title: "", fields: overrides.filter(active) }]
    : props.page === "basic"
      ? groups.slice(0, 1)
      : groups
          .slice(1)
          .filter(
            (g) =>
              g.fields !== limits ||
              enabled("references"),
          ).map(g=>({...g,fields:g.fields.filter(k=>!support[k]||enabled(support[k]))})),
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
  if (k in flags) set(k, enabled(k,props.defaults[k]));
}
function set(k, v) {
  const next = { ...props.row };
  if(k==="references"&&v!=null)v=v?"optional":"none"
  if (v == null || v === "" || (Array.isArray(v) && !v.length)) delete next[k];
  else next[k] = v;
  if (k === "references" && v === "none") {
    delete next.min_refs;
    delete next.max_refs;
    delete next.edit;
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
<style scoped>
.capabilities .switch-line{padding:8px 14px;border:1px solid var(--stats-border);border-radius:12px;min-height:60px}
@media(min-width:900px){.capabilities>div:first-child .cfg-grid{grid-template-columns:repeat(3,minmax(0,1fr))}}

.override-row{display:grid;grid-template-columns:1fr 1fr 2fr auto;align-items:center;gap:14px;padding:12px 0;border-bottom:1px solid var(--stats-border);overflow-wrap:anywhere}
@media(max-width:720px){.override-row{grid-template-columns:1fr auto}.override-row>span{grid-row:2}.override-row>button{grid-column:2;grid-row:1}.override-row>:nth-child(3){grid-column:1/-1}}
</style>