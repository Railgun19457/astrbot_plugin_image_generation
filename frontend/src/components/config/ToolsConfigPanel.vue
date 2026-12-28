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
  生图工具:
    "控制 generate_image 和 list_image_models。支持文生图、聊天参考图、引用本人历史任务原图继续改图，以及按需静默生成中间素材（历史引用和静默素材依赖生图任务工具）。",
  预设查询工具: "查看可用预设与人设列表及详情。",
  生图任务工具:
    "查询本人任务列表与详情、按编号视觉预览（最多 4 张）、按编号选择性投递及取消任务。关闭后模型无法访问历史任务产物；开启后任务详情可能将本地原图绝对路径传给对话模型供应商。",
  预设编辑工具: "创建、覆盖或删除提示词预设（不编辑人设）。",
};
</script>
