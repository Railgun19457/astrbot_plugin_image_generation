<script setup>
import SchemaField from "./SchemaField.vue";
import SchemaSection from "./SchemaSection.vue";
defineProps({
  sections: Array,
  fields: Object,
  target: Function,
  errorFor: Function,
});
</script>
<template>
  <SchemaSection
    v-for="section in sections"
    :key="section.id"
    :section="section"
  >
    <div class="schema-grid">
      <div
        v-for="key in section.fields"
        :key="key"
        :class="{
          wide:
            fields[key].editor_mode ||
            ['list', 'text', 'json', 'object', 'template_list'].includes(
              fields[key].type,
            ),
        }"
      >
        <slot :name="fields[key].component || key" :field="key">
          <SchemaField
            v-model="target(key)[key]"
            :meta="fields[key]"
            :label="
              (fields[key].description || key) +
              (fields[key].required ? ' *' : '')
            "
            :error="errorFor?.(key)"
          />
        </slot>
      </div>
    </div>
  </SchemaSection>
</template>
<style scoped>
.schema-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 18px;
  align-items: end;
}
.schema-grid > div {
  min-width: 0;
}
.wide {
  grid-column: 1/-1;
}
</style>
