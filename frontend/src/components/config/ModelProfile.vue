<template>
  <v-defaults-provider
    :defaults="{
      VTextField: field,
      VSelect: field,
      VCombobox: field,
      VTextarea: field,
    }"
  >
    <div class="profile-fields">
      <p class="section-subtitle mb-4">
        未设置的字段继承远端能力或供应商默认值。
      </p>
      <template v-if="model">
        <v-btn v-if="addShortcut && form.name" variant="text" color="primary" @click="addShortcut({model:form.name+'/'+model})">为此渠道创建快捷指令</v-btn>
        <p v-if="remote" class="mb-3">
          远端快照：{{ remote.name }} · {{ remote.description }}
        </p>
        <div class="d-flex flex-wrap ga-2 mb-4">
          <v-chip v-for="(label,k) in sources" :key="k" size="small"
            :color="row?.[k] != null ? 'primary' : undefined">
            {{ label }} · {{ row?.[k] != null ? '本地覆盖' : remote?.capabilities?.[k] != null ? '远端发现' : '供应商默认' }}
          </v-chip>
        </div>
        <v-btn v-if="!row" variant="tonal" @click="create">自定义此模型</v-btn>
        <div v-else class="cfg-grid">
          <v-text-field v-model="row.logical_id" label="逻辑模型 ID" :placeholder="model" hint="留空按上游 ID 分组，相同 ID 共用渠道。" persistent-hint />
          <v-text-field v-model="row.display_name" label="显示名称" />
          <v-text-field v-model="row.description" label="用途描述" />
          <v-combobox
            v-for="(label, k) in lists"
            :key="k"
            v-model="row[k]"
            :label="label"
            multiple
            chips
            closable-chips
          />
          <template
            v-if="['custom_http', 'openai'].includes(form.__template_key)"
          >
            <v-select
              v-model="row.default_size"
              :items="row.sizes || []"
              clearable
              label="默认像素尺寸"
              hint="未指定时采用原生尺寸列表首项"
              persistent-hint
            />
            <v-select
              v-model="row.size_policy"
              label="尺寸策略"
              :placeholder="
                form.__template_key === 'custom_http' ? '自动匹配' : '严格校验'
              "
              :items="[
                { title: '自动匹配', value: 'nearest' },
                { title: '严格校验', value: 'strict' },
                { title: '固定尺寸', value: 'fixed' },
              ]"
            />
          </template>
          <v-select
            v-model="row.references"
            clearable
            label="参考图（留空继承）"
            :items="['none', 'optional', 'required']"
            @click:clear="clearRef"
          />
          <v-text-field
            v-for="(label, k) in limits"
            :key="k"
            v-model.number="row[k]"
            type="number"
            min="0"
            :label="label"
          />
          <v-select
            v-for="(label, k) in flags"
            :key="k"
            :model-value="row[k] ?? 'default'"
            :label="label"
            :items="choices"
            @update:model-value="setFlag(k, $event)"
          />
          <v-textarea
            v-if="form.__template_key === 'custom_http'"
            label="扩展参数定义 JSON"
            :model-value="parameterText"
            @update:model-value="setParameters"
            placeholder='{"seed":{"type":"int","default":1,"min":0}}'
            :error-messages="parameterError"
            rows="3"
          />
          <v-btn variant="text" @click="remove">撤销此模型覆盖</v-btn>
        </div>
      </template>
    </div>
  </v-defaults-provider>
</template>
<script setup>
import { computed, inject } from "vue";
const addShortcut = inject("addShortcut");
const props = defineProps({ form: Object, id: String });
const field = {
  density: "comfortable",
  variant: "outlined",
  hideDetails: "auto",
};
const model = computed(() => props.id);
const row = computed(() =>
  Object.hasOwn(props.form.model_profiles || {}, model.value)
    ? props.form.model_profiles[model.value]
    : null,
);
const parameterText = computed(() =>
  typeof row.value?.parameters === "string"
    ? row.value.parameters
    : JSON.stringify(row.value?.parameters || {}, null, 2),
);
const parameterError = computed(() =>
  typeof row.value?.parameters === "string" ? "请填写合法 JSON 对象" : "",
);
function setParameters(text) {
  try {
    const value = JSON.parse(text || "{}");
    if (!value || Array.isArray(value) || typeof value !== "object")
      throw Error();
    row.value.parameters = value;
  } catch {
    row.value.parameters = text;
  }
}
const remote = computed(() =>
  props.form.model_cache?.find((m) => m.id === model.value),
);
function create() {
  props.form.model_profiles = {
    ...props.form.model_profiles,
    [model.value]: {},
  };
}
function remove() {
  delete props.form.model_profiles[model.value];
}
function clearRef() {
  delete row.value.references;
}
function setFlag(k, v) {
  if (v === "default") delete row.value[k];
  else row.value[k] = v;
}
const sources = {text_to_image:"文生图", references:"参考图", edit:"编辑", gif:"GIF", sizes:"原生尺寸"};
const choices = [
  { title: "默认", value: "default" },
  { title: "是", value: true },
  { title: "否", value: false },
];
const lists = {
  aliases: "别名",
  tags: "自动匹配标签",
  aspect_ratios: "宽高比",
  resolutions: "分辨率档位（如 1K、2K）",
  sizes: "原生尺寸（如 1024x1024）",
};
const limits = {
  priority: "自动优先级",
  min_refs: "最少参考图",
  max_refs: "最多参考图（0 不限）",
};
const flags = {
  enabled: "启用模型",
  selectable: "允许主动指定",
  auto_select: "参与自动选择",
  text_to_image: "支持文生图",
  edit: "支持编辑",
  gif: "支持 GIF",
};
</script>
