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
      <template v-if="model">
        <p class="mb-4">未覆盖的字段继承逻辑模型、远端发现或供应商默认能力。</p>
        <v-btn v-if="!row" variant="tonal" @click="create"
          >设置归属与覆盖</v-btn
        >
        <div v-else class="cfg-grid">
          <FormField kind="combobox"
            v-model="row.logical_id"
            label="逻辑模型 ID"
            :items="groups.map((g) => g.id)"
            :placeholder="model"
            clearable
          />
          <FormField kind="text-field"
            v-model.number="row.priority"
            label="渠道优先级"
            type="number"
            min="0"
          />
          <v-switch
            :model-value="row.enabled ?? true"
            label="启用渠道"
            @update:model-value="row.enabled = $event"
          />
          <v-btn variant="text" @click="resetOverrides">恢复继承</v-btn>
          <LogicalFields
            class="all-fields"
            :row="row"
            @update="form.model_profiles[model] = $event"
          />
          <template
            v-if="['custom_http', 'openai'].includes(form.__template_key)"
          >
            <FormField kind="select"
              v-model="row.default_size"
              :items="row.sizes || inheritedSizes"
              clearable
              label="默认像素尺寸"
              hint="未指定时采用原生尺寸列表首项"
            />
            <FormField kind="select"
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
          <FormField kind="textarea"
            v-if="form.__template_key === 'custom_http'"
            label="扩展参数定义 JSON"
            :model-value="parameterText"
            @update:model-value="setParameters"
            placeholder='{"seed":{"type":"int","default":1,"min":0}}'
            :error-messages="parameterError"
            rows="3"
          />
        </div>
      </template>
    </div>
  </v-defaults-provider>
</template>
<script setup>
import { computed } from "vue";
import LogicalFields from "./LogicalFields.vue";
const props = defineProps({ form: Object, id: String, groups: Array });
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
const inheritedSizes = computed(
  () =>
    props.groups.find(
      (g) =>
        g.id.toLowerCase() ===
        (row.value?.logical_id || model.value).toLowerCase(),
    )?.defaults.sizes || [],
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
function create() {
  props.form.model_profiles = {
    ...props.form.model_profiles,
    [model.value]: {},
  };
}
function resetOverrides() {
  const { logical_id, priority, enabled } = row.value;
  props.form.model_profiles[model.value] = { logical_id, priority, enabled };
}
</script>
<style scoped>
.all-fields {
  grid-column: 1/-1;
}
</style>
