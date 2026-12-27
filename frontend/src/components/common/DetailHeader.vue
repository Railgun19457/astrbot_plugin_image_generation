<template>
  <section class="stat-card panel-card detail-header-card">
    <div class="detail-header__top">
      <div class="detail-header__left">
        <v-btn
          variant="tonal"
          rounded="lg"
          prepend-icon="$arrowLeft"
          @click="$emit('back')"
        >
          {{ backLabel }}
        </v-btn>
        <h2 class="section-title">{{ title }}</h2>
        <span
          v-if="badge"
          class="provider-card__type mt-0"
          :class="{ 'provider-card__type--muted': badgeMuted }"
        >
          {{ badge }}
        </span>
      </div>

      <div v-if="$slots.actions" class="detail-header__actions">
        <slot name="actions" />
      </div>
    </div>

    <div v-if="$slots.below" class="mt-4">
      <slot name="below" />
    </div>
  </section>
</template>

<script setup>
defineProps({
  title: { type: String, required: true },
  badge: { type: String, default: "" },
  badgeMuted: Boolean,
  backLabel: { type: String, default: "返回列表" },
});
defineEmits(["back"]);
</script>

<style scoped>
.detail-header-card {
  padding: 18px 22px;
}

.detail-header__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}

.detail-header__left {
  min-width: 0;
  overflow-wrap: anywhere;
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.detail-header__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
