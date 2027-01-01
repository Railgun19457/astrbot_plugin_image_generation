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
        <div class="d-flex flex-wrap ga-3 align-center">
          <div class="cfg-grid all-fields" style="width: 100%">
            <v-btn variant="text" @click="move = !move">移动到其他模型</v-btn>
            <FormField
              v-if="move"
              class="all-fields"
              kind="combobox"
              :model-value="row.logical_id || model"
              @update:model-value="set('logical_id', $event)"
              label="逻辑模型 ID"
              :items="groups.map((g) => g.id)"
              :placeholder="model"
              clearable
            />
            <v-btn variant="text" @click="resetOverrides">清除全部覆盖</v-btn>
          </div>

          <p v-if="defaults.limits && defaults.supports_pixels">
            尺寸上限 {{ defaults.limits.max_width }} ×
            {{ defaults.limits.max_height }}，步进
            {{ defaults.limits.step_x }} × {{ defaults.limits.step_y }}，最多
            {{ defaults.limits.max_pixels }} 像素
          </p>
          <p v-if="defaults.policy?.retry === false">每张图只提交一次</p>
          <p v-for="(value, key) in defaults.defaults" :key="key">
            继承 · {{ key }} {{ value }}
          </p>
          <ParameterFields
            :specs="defaults.parameter_schema"
            :negative="defaults.negative_prompt"
            v-model="entry.parameters"
          />
          <LogicalFields
            style="width: 100%"
            :key="reset"
            class="all-fields"
            :defaults="defaults"
            override
            :row="row"
            @update="entry.capabilities = $event"
          />

          <FormField
            kind="textarea"
            v-if="defaults.dynamic_parameters"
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
import { computed, ref } from "vue";
import ParameterFields from "../schema/ParameterFields.vue";
import LogicalFields from "./LogicalFields.vue";

const move = ref(false);
const reset = ref(0);
const props = defineProps({
  entry: Object,
  groups: Array,
  defaults: Object,
});

const field = {
  density: "comfortable",
  variant: "outlined",
  hideDetails: "auto",
};

const model = computed(() => props.entry.id);
const row = computed(() => props.entry.capabilities);
function set(key, value) {
  row.value[key] = value;
}
const parameterText = computed(() =>
  typeof props.entry.specs === "string"
    ? props.entry.specs
    : JSON.stringify(props.entry.specs || {}, null, 2),
);

const parameterError = computed(() =>
  typeof props.entry.specs === "string" ? "请填写合法 JSON 对象" : "",
);

function setParameters(text) {
  try {
    const value = JSON.parse(text || "{}");
    if (!value || Array.isArray(value) || typeof value !== "object") {
      throw Error();
    }
    props.entry.specs = value;
  } catch {
    props.entry.specs = text;
  }
}

function resetOverrides() {
  reset.value += 1;
  const { logical_id, priority } = row.value;
  props.entry.capabilities = { logical_id, priority };
  props.entry.parameters = {};
  delete props.entry.specs;
}
</script>

<style scoped>
.all-fields {
  grid-column: 1 / -1;
}
</style>
