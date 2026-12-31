<script setup>
import SchemaField from "./SchemaField.vue";
import SchemaSection from "./SchemaSection.vue";
defineProps({
  sections: Array,
  fields: Object,
  form: Object,
  errorFor: Function,
});
</script>
<template>
  <SchemaSection
    v-for="section in sections"
    :key="section.id"
    :section="section"
  >
    <template v-for="key in section.fields" :key="key">
      <slot :name="fields[key].component || 'default'" :field="key">
        <SchemaField
          v-model="form[key]"
          :meta="fields[key]"
          :label="
            (fields[key].description || key) +
            (fields[key].required ? ' *' : '')
          "
          :error="errorFor?.(key)"
        />
      </slot>
    </template>
  </SchemaSection>
</template>
