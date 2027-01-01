<template>
  <section class="stat-card panel-card">
    <div class="card-head compact">
      <div class="d-flex align-center ga-2 flex-wrap">
        <h3 class="section-title">
          {{ meta.description || "工作流文件" }}
        </h3>
        <HelpTip v-if="meta.hint" :text="meta.hint" />
        <v-chip
          size="x-small"
          variant="tonal"
          :color="activeWorkflowPath ? 'success' : 'warning'"
        >
          {{ activeWorkflowPath ? "已上传" : "未上传" }}
        </v-chip>
      </div>
      <div class="inline-actions">
        <v-btn
          color="primary"
          variant="tonal"
          rounded="lg"
          prepend-icon="$upload"
          :loading="workflowUpload.busy"
          @click="triggerWorkflowUpload"
        >
          {{ activeWorkflowPath ? "重新上传" : "上传工作流 JSON" }}
        </v-btn>
        <v-btn
          v-if="activeWorkflowPath"
          size="small"
          variant="text"
          color="error"
          prepend-icon="$delete"
          :disabled="workflowUpload.busy"
          @click="clearWorkflowFile"
        >
          移除
        </v-btn>
      </div>
    </div>

    <input
      ref="workflowFileInput"
      type="file"
      accept=".json,application/json"
      class="sr-only"
      @change="handleWorkflowFileSelect"
    />

    <div
      class="workflow-dropzone"
      :class="{
        'workflow-dropzone--filled': Boolean(activeWorkflowPath),
        'workflow-dropzone--dragging': workflowUpload.dragging,
      }"
      :role="activeWorkflowPath ? undefined : 'button'"
      :tabindex="activeWorkflowPath ? undefined : 0"
      @click="!activeWorkflowPath && triggerWorkflowUpload()"
      @keydown.enter.prevent="!activeWorkflowPath && triggerWorkflowUpload()"
      @dragover.prevent="workflowUpload.dragging = true"
      @dragleave.prevent="workflowUpload.dragging = false"
      @drop.prevent="handleWorkflowDrop"
    >
      <template v-if="activeWorkflowPath">
        <v-icon icon="$success" color="success" size="22" />
        <div class="workflow-dropzone__body">
          <div class="workflow-dropzone__name">
            {{ workflowFileName(activeWorkflowPath) }}
          </div>
          <div class="workflow-dropzone__meta">
            <span class="mono">{{ activeWorkflowPath }}</span>
            <span v-if="activeWorkflowMeta">
              {{ activeWorkflowMeta.nodeCount }} 个节点 ·
              {{ formatFileSize(activeWorkflowMeta.size) }}
            </span>
          </div>
        </div>
      </template>
      <template v-else>
        <v-icon icon="$upload" color="primary" size="22" />
        <div class="workflow-dropzone__body">
          <div class="workflow-dropzone__name">
            点击右上角按钮或将 .json 文件拖拽到此处
          </div>
          <div class="workflow-dropzone__meta">
            仅支持 ComfyUI「导出（API）」生成的 API 格式 JSON（上限 5MB）
          </div>
        </div>
      </template>
    </div>

    <div v-if="workflowUpload.error" class="oauth-error-banner">
      <v-icon icon="$alert" size="18" />
      <span>{{ workflowUpload.error }}</span>
    </div>
  </section>
</template>
<script setup>
import { computed, inject, ref, reactive, onBeforeUnmount } from "vue";
import HelpTip from "../common/HelpTip.vue";
import { uploadFile } from "../../api";
const props = defineProps({ config: Object, meta: Object });
const notify = inject("notify", () => {});
let disposed = false;
onBeforeUnmount(() => {
  disposed = true;
});
const workflowFileInput = ref(null);
const workflowUpload = reactive({
  busy: false,
  dragging: false,
  error: "",
  meta: {},
});

const activeWorkflowPath = computed(
  () => props.config.workflow_file?.[0] || "",
);
const activeWorkflowMeta = computed(
  () => workflowUpload.meta[activeWorkflowPath.value] || null,
);

function workflowFileName(path) {
  return (
    String(path || "")
      .split(/[\\/]/)
      .pop() || path
  );
}

function formatFileSize(bytes) {
  const value = Number(bytes || 0);
  if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(2)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${value} B`;
}

function triggerWorkflowUpload() {
  if (workflowUpload.busy) return;
  workflowFileInput.value?.click();
}

async function uploadWorkflowFile(file) {
  if (!file || workflowUpload.busy) return;
  workflowUpload.error = "";
  if (
    !String(file.name || "")
      .toLowerCase()
      .endsWith(".json")
  ) {
    workflowUpload.error = "请选择 .json 格式的 ComfyUI API 工作流文件";
    notify(workflowUpload.error, "error");
    return;
  }
  if (file.size > 5 * 1024 * 1024) {
    workflowUpload.error = "工作流文件超过大小限制 (5MB)";
    notify(workflowUpload.error, "error");
    return;
  }

  workflowUpload.busy = true;
  try {
    const res = await uploadFile(
      "page/config/files/upload/comfyui_workflow",
      file,
    );
    if (disposed) return;
    if (!res?.path) throw new Error("未取得工作流文件路径");
    props.config.workflow_file = [res.path];
    workflowUpload.meta[res.path] = {
      nodeCount: Number(res.node_count || 0),
      size: Number(res.size || file.size || 0),
    };
    notify(
      res.node_count
        ? `已上传工作流（${res.node_count} 个节点），保存配置后生效`
        : "已上传工作流文件，保存配置后生效",
    );
  } catch (error) {
    if (disposed) return;
    workflowUpload.error = error?.message || "上传工作流文件失败";
    notify(workflowUpload.error, "error");
  } finally {
    if (!disposed) {
      workflowUpload.busy = false;
    }
  }
}

async function handleWorkflowFileSelect(event) {
  const file = event?.target?.files?.[0];
  if (event?.target) event.target.value = "";
  if (file) await uploadWorkflowFile(file);
}

async function handleWorkflowDrop(event) {
  workflowUpload.dragging = false;
  const file = event?.dataTransfer?.files?.[0];
  if (file) await uploadWorkflowFile(file);
}

function clearWorkflowFile() {
  props.config.workflow_file = [];
  workflowUpload.error = "";
}

defineExpose({ busy: computed(() => workflowUpload.busy) });
</script>
<style scoped>
.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.oauth-error-banner {
  margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-radius: 10px;
  border: 1px solid rgba(var(--v-theme-error), 0.45);
  color: rgb(var(--v-theme-error));
  font-size: 13px;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}

.workflow-dropzone {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px dashed var(--stats-border);
  background: var(--stats-soft);
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.workflow-dropzone--filled {
  border-style: solid;
  cursor: default;
}

.workflow-dropzone--dragging {
  border-color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.08);
}

.workflow-dropzone__body {
  flex: 1 1 0;
  min-width: 0;
}

.workflow-dropzone__name {
  font-size: 14px;
  font-weight: 600;
  color: var(--stats-text);
  overflow-wrap: anywhere;
}

.workflow-dropzone__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--stats-muted);
  overflow-wrap: anywhere;
}
</style>
