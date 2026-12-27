<template>
  <div class="provider-card">
    <div class="provider-card__head">
      <div class="provider-card__title-wrap">
        <div class="provider-card__name text-truncate" :title="title">
          {{ title }}
        </div>
        <span
          v-if="badge"
          class="provider-card__type"
          :class="{ 'provider-card__type--muted': badgeMuted }"
        >
          {{ badge }}
        </span>
      </div>
      <div v-if="$slots.actions" class="provider-card__actions">
        <slot name="actions" />
      </div>
    </div>

    <div v-if="$slots.meta" class="provider-card__meta">
      <slot name="meta" />
    </div>

    <slot name="extra" />

    <div v-if="chips.length" class="provider-card__models">
      <span
        v-for="chip in chips.slice(0, maxChips)"
        :key="chip"
        class="model-chip"
      >
        {{ chip }}
      </span>
      <span
        v-if="chips.length > maxChips"
        class="model-chip model-chip--more"
      >
        +{{ chips.length - maxChips }}
      </span>
    </div>
  </div>
</template>

<script setup>
defineProps({
  title: { type: String, required: true },
  badge: { type: String, default: "" },
  badgeMuted: Boolean,
  chips: { type: Array, default: () => [] },
  maxChips: { type: Number, default: 6 },
});
</script>
