<template>
  <div class="cfg-stack">
    <CommandOverview v-if="section === 'shortcuts'" :config="config" />
    <section v-else class="stat-card panel-card">
      <h2 class="section-title mb-3">LLM 工具</h2>
      <div
        v-for="(desc, tool) in LLM_TOOL_OPTIONS"
        :key="tool"
        class="d-flex align-center justify-space-between py-3 border-b ga-3"
      >
        <div>
          <strong>{{ tool }}</strong>
          <div class="text-body-2 text-medium-emphasis">{{ desc }}</div>
        </div>
        <v-switch
          v-model="config.enable_llm_tool"
          color="primary"
          inset
          multiple
          :aria-label="tool"
          :value="tool"
          hide-details
          class="flex-grow-0"
        />
      </div>
    </section>
  </div>
</template>

<script setup>
import CommandOverview from "./CommandOverview.vue";

defineProps({
  section: { type: String, required: true },
  config: { type: Object, required: true },
});

const LLM_TOOL_OPTIONS = {
  生图工具: "生成图片或编辑参考图",
  预设查询工具: "查看可用预设",
  生图任务工具: "查询生图任务和生成结果",
  预设编辑工具: "管理提示词预设",
};
</script>
