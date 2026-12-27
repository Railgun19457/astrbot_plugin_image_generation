<template>
  <v-btn
    icon="$delete"
    color="error"
    variant="text"
    size="small"
    :title="label"
    :aria-label="label"
    :disabled="disabled"
    @click.stop="confirm ? (open = true) : emit('remove')"
  />
  <v-dialog v-if="confirm" v-model="open" max-width="440">
    <v-card class="ig-dialog-card">
      <v-card-title>{{ label }}</v-card-title>
      <v-card-text>{{ confirm }}</v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="open = false">取消</v-btn>
        <v-btn
          color="error"
          variant="flat"
          @click="
            open = false;
            emit('remove');
          "
          >删除</v-btn
        >
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
<script setup>
import { ref } from "vue";
defineProps({
  label: { type: String, default: "删除" },
  confirm: String,
  disabled: Boolean,
});
const emit = defineEmits(["remove"]);
const open = ref(false);
</script>
