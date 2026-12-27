<template>
  <v-menu
    v-model="open"
    :close-on-content-click="false"
    location="bottom start"
    offset="4"
  >
    <template #activator="{ props: menuProps }">
      <button
        v-bind="menuProps"
        type="button"
        class="inline-select"
        :class="{
          'inline-select--sm': compact,
          'inline-select--placeholder': !selectedTitle,
          'inline-select--open': open,
        }"
      >
        <span class="inline-select__text">{{
          selectedTitle || placeholder
        }}</span>
        <span class="inline-select__caret" aria-hidden="true">▾</span>
      </button>
    </template>

    <div class="inline-select-menu" @click.stop>
      <input
        v-if="searchable && items.length > 5"
        v-model="query"
        type="text"
        class="inline-select-menu__search"
        placeholder="搜索..."
        autofocus
      />
      <div class="inline-select-menu__list">
        <button
          v-for="item in filtered"
          :key="item.value"
          type="button"
          class="inline-select-menu__item"
          :class="{
            'inline-select-menu__item--active':
              !actionMode && item.value === modelValue,
          }"
          @click="choose(item.value)"
        >
          <span class="inline-select-menu__title">{{ item.title }}</span>
        </button>
        <div v-if="!filtered.length" class="inline-select-menu__empty">
          无匹配项
        </div>
      </div>
    </div>
  </v-menu>
</template>

<script setup>
import { computed, ref, watch } from "vue";

const props = defineProps({
  modelValue: { type: String, default: "" },
  items: { type: Array, default: () => [] },
  placeholder: { type: String, default: "请选择..." },
  compact: Boolean,
  searchable: Boolean,
  actionMode: Boolean,
});

const emit = defineEmits(["update:modelValue", "select"]);
const open = ref(false);
const query = ref("");

watch(open, (val) => {
  if (!val) query.value = "";
});

const normalized = computed(() =>
  props.items.map((item) =>
    typeof item === "string"
      ? { value: item, title: item }
      : { value: item.value, title: item.title ?? item.value, aliases: item.aliases },
  ),
);

const selectedTitle = computed(() => {
  if (props.actionMode || !props.modelValue) return "";
  return (
    normalized.value.find((i) => i.value === props.modelValue)?.title ||
    props.modelValue
  );
});

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase();
  if (!q) return normalized.value;
  return normalized.value.filter((i) =>
    [i.title, i.value, ...(i.aliases || [])]
      .join(" ")
      .toLowerCase()
      .includes(q),
  );
});

function choose(value) {
  emit("select", value);
  if (!props.actionMode) emit("update:modelValue", value);
  open.value = false;
}
</script>

<style scoped>
.inline-select {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  width: 100%;
  min-width: 0;
  padding: 5px 8px;
  border-radius: 7px;
  border: 1px solid var(--stats-border);
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
  font-size: 12.5px;
  line-height: 1.35;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease;
}

.inline-select:hover,
.inline-select--open {
  border-color: rgb(var(--v-theme-primary));
}

.inline-select--sm {
  width: 78px;
  flex-shrink: 0;
}

.inline-select--placeholder .inline-select__text {
  color: var(--stats-muted);
}

.inline-select__text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inline-select__caret {
  font-size: 11px;
  color: var(--stats-muted);
  flex-shrink: 0;
}

.inline-select-menu {
  min-width: 168px;
  max-width: 280px;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
  border: 1px solid var(--stats-border);
  border-radius: 11px;
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.16);
  padding: 6px;
}

.inline-select-menu__search {
  width: 100%;
  padding: 6px 9px;
  margin-bottom: 5px;
  border-radius: 7px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  color: inherit;
  font-size: 12.5px;
  outline: none;
}

.inline-select-menu__search:focus {
  border-color: rgb(var(--v-theme-primary));
}

.inline-select-menu__list {
  max-height: 240px;
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.inline-select-menu__item {
  display: flex;
  align-items: center;
  width: 100%;
  padding: 7px 9px;
  border-radius: 7px;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.12s ease;
}

.inline-select-menu__item:hover {
  background: rgba(var(--v-theme-primary), 0.1);
}

.inline-select-menu__item--active {
  background: rgba(var(--v-theme-primary), 0.14);
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}

.inline-select-menu__title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inline-select-menu__empty {
  padding: 12px 8px;
  text-align: center;
  font-size: 12.5px;
  color: var(--stats-muted);
}
</style>
