<template>
  <div class="form-field" :class="$attrs.class" :style="$attrs.style">
    <label v-if="label" :for="id">{{ label }}</label>
    <component
      :is="controls[kind]"
      :id="id"
      hide-details="auto"
      v-bind="controlAttrs()"
    >
      <template v-for="(_, slot) in $slots" #[slot]="args">
        <slot :name="slot" v-bind="args || {}" />
      </template>
    </component>
  </div>
</template>
<script setup>
import { useAttrs, useId } from "vue";
import {
  VTextField,
  VSelect,
  VAutocomplete,
  VCombobox,
  VTextarea,
} from "vuetify/components";
defineOptions({ inheritAttrs: false });
defineProps({ label: String, kind: String });
const controls = {
  "text-field": VTextField,
  select: VSelect,
  autocomplete: VAutocomplete,
  combobox: VCombobox,
  textarea: VTextarea,
};
const attrs = useAttrs();
const id = attrs.id || useId();
function controlAttrs() {
  const { class: cls, style, ...rest } = attrs;
  return rest;
}
</script>
<style scoped>
.form-field {
  min-width: 0;
  flex: 1 1 auto;
}
label {
  display: block;
  font-size: 14px;
  font-weight: 500;
  line-height: 1.5;
  margin-bottom: 7px;
  overflow-wrap: anywhere;
}
</style>
