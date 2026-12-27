<template>
  <div class="cfg-field" :class="{ 'cfg-field--disabled': disabled }">
    <div v-if="label || $slots['label-extra']" class="cfg-field__head">
      <div class="cfg-field__title-row">
        <span class="cfg-field__label">{{ label }}</span>
        <span v-if="required" class="cfg-field__req" aria-hidden="true">*</span>
        <HelpTip v-if="description && label && !important" :text="description" />
        <span v-if="badge" class="cfg-field__badge">{{ badge }}</span>
      </div>
      <div v-if="$slots['label-extra']" class="cfg-field__extra">
        <slot name="label-extra" />
      </div>
    </div>

    <div class="cfg-field__control">
      <slot />
    </div>

    <p v-if="error" class="cfg-field__error">
      {{ error }}
    </p>
    <p v-else-if="description && (!label || important)" class="cfg-field__desc">
      {{ description }}
    </p>
  </div>
</template>

<script setup>
import HelpTip from "../common/HelpTip.vue";
defineProps({
  label: { type: String, default: "" },
  important: Boolean,
  description: { type: String, default: "" },
  badge: { type: String, default: "" },
  error: { type: String, default: "" },
  required: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
});
</script>

<style scoped>
.cfg-field {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
}

.cfg-field--disabled {
  opacity: 0.62;
}

.cfg-field__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.cfg-field__title-row {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.cfg-field__label {
  font-size: 14.5px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--stats-text);
}

.cfg-field__req {
  color: rgb(var(--v-theme-error));
  font-weight: 700;
}

.cfg-field__badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.cfg-field__extra {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.cfg-field__control {
  min-width: 0;
}

.cfg-field__desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--stats-muted);
}

.cfg-field__error {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
  font-weight: 500;
  color: rgb(var(--v-theme-error));
}
</style>
