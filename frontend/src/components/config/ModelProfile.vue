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
        <div class="cfg-grid">
          <FormField
            kind="combobox"
            :model-value="row.logical_id || model"
            @update:model-value="set('logical_id', $event)"
            label="逻辑模型 ID"
            :items="groups.map((g) => g.id)"
            :placeholder="model"
            clearable
          />
          <v-switch
            :model-value="row.enabled ?? true"
            label="启用此关联"
            @update:model-value="set('enabled', $event)"
          />
          <v-btn variant="text" @click="resetOverrides">清除全部覆盖</v-btn>
          <LogicalFields
            class="all-fields"
            :defaults="defaults"
            override
            :row="row"
            @update="
              form.model_profiles = { ...form.model_profiles, [model]: $event }
            "
          />
          <FormField
            kind="textarea"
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
const props = defineProps({
  form: Object,
  id: String,
  groups: Array,
  defaults: Object,
});
const field = {
  density: "comfortable",
  variant: "outlined",
  hideDetails: "auto",
};
const model = computed(() => props.id);
const row = computed(() =>
  Object.hasOwn(props.form.model_profiles || {}, model.value)
    ? props.form.model_profiles[model.value]
    : {},
);
function set(key, value) {
  props.form.model_profiles = {
    ...props.form.model_profiles,
    [model.value]: { ...row.value, [key]: value },
  };
}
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
    set("parameters", value);
  } catch {
    set("parameters", text);
  }
}
function resetOverrides() {
  const { logical_id, priority, enabled } = row.value;
  props.form.model_profiles = {
    ...props.form.model_profiles,
    [model.value]: { logical_id, priority, enabled },
  };
}
</script>
<style scoped>
.all-fields {
  grid-column: 1/-1;
}
</style>
