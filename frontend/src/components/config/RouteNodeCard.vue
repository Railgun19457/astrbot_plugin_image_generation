<template>
  <div
    class="cf-node"
    :class="[
      roleClass,
      {
        'cf-node--compact': isCompact,
        'cf-node--active': active,
        'cf-node--visited': visited,
      },
    ]"
  >
    <Handle
      v-if="node.type !== 'start'"
      type="target"
      :position="Position.Left"
      class="cf-handle-in"
    />

    <!-- Draggable Header -->
    <div class="cf-node__head">
      <span class="cf-node__title">{{ title }}</span>
      <button
        v-if="node.type !== 'start'"
        type="button"
        class="cf-icon-btn nodrag nopan"
        title="删除节点"
        @click.stop="$emit('remove', node.id)"
      >
        ×
      </button>
    </div>

    <!-- Inline Editable Body (interactive controls use nodrag nopan nowheel; Handles stay unobstructed) -->
    <div class="cf-node__body">
      <template v-if="node.type === 'start'">
        <div class="cf-port-row">
          <span>输入请求</span>
          <Handle
            type="source"
            id="next"
            :position="Position.Right"
            class="cf-handle-out"
          />
        </div>
      </template>

      <template v-else-if="['has_refs', 'edit', 'gif'].includes(node.type)">
        <div v-for="p in ports" :key="p.id" class="cf-port-row">
          <span>{{ p.label }}</span>
          <Handle
            type="source"
            :id="p.id"
            :position="Position.Right"
            class="cf-handle-out"
          />
        </div>
      </template>

      <template v-else-if="node.type === 'available'">
        <div class="cf-field nodrag nopan nowheel">
          <InlineSelect
            v-model="node.settings.model"
            :items="options"
            placeholder="选择待检查模型..."
            searchable
          />
        </div>
        <div v-for="p in ports" :key="p.id" class="cf-port-row">
          <span>{{ p.label }}</span>
          <Handle
            type="source"
            :id="p.id"
            :position="Position.Right"
            class="cf-handle-out"
          />
        </div>
      </template>

      <template v-else-if="node.type === 'model'">
        <div class="cf-field nodrag nopan nowheel">
          <div
            v-for="(mid, idx) in node.settings.models"
            :key="mid + idx"
            class="cf-model-item"
          >
            <span class="cf-model-item__idx">{{ idx + 1 }}</span>
            <span class="cf-model-item__name" :title="optionTitle(mid)">
              {{ optionTitle(mid) }}
            </span>
            <button
              type="button"
              class="cf-mini-btn"
              :disabled="idx === 0"
              title="上移"
              @click="moveModel(idx, -1)"
            >
              ↑
            </button>
            <button
              type="button"
              class="cf-mini-btn"
              :disabled="idx === node.settings.models.length - 1"
              title="下移"
              @click="moveModel(idx, 1)"
            >
              ↓
            </button>
            <button
              type="button"
              class="cf-mini-btn cf-mini-btn--danger"
              title="移除"
              @click="node.settings.models.splice(idx, 1)"
            >
              ×
            </button>
          </div>
          <InlineSelect
            action-mode
            searchable
            placeholder="＋ 添加候选模型..."
            :items="
              options.filter((o) => !node.settings.models.includes(o.value))
            "
            @select="addModelCandidate"
          />
        </div>
      </template>

      <template v-else-if="node.type === 'reject'">
        <div class="cf-field nodrag nopan nowheel">
          <textarea
            class="cf-input cf-textarea"
            rows="2"
            placeholder="输入拒绝原因提示..."
            v-model="node.settings.message"
          />
        </div>
      </template>

      <template v-else>
        <div v-if="node.type === 'keyword'" class="cf-toggles nodrag nopan nowheel">
          <label class="cf-check">
            <input type="checkbox" v-model="node.settings.merged" />
            <span>含预设/人设</span>
          </label>
          <label class="cf-check">
            <input type="checkbox" v-model="node.settings.ignore_case" />
            <span>忽略大小写</span>
          </label>
        </div>

        <div
          v-for="(b, idx) in node.settings.branches"
          :key="b.id"
          class="cf-branch"
        >
          <div class="cf-branch__head">
            <span class="cf-branch__label">
              {{
                node.type === "weight"
                  ? `分支 ${idx + 1} · ${weightPercent(b)}`
                  : `分支 ${idx + 1}`
              }}
            </span>
            <div class="cf-branch__ops nodrag nopan">
              <button
                type="button"
                class="cf-mini-btn"
                :disabled="idx === 0"
                title="上移"
                @click="$emit('move-branch', node, idx, -1)"
              >
                ↑
              </button>
              <button
                type="button"
                class="cf-mini-btn"
                :disabled="idx === node.settings.branches.length - 1"
                title="下移"
                @click="$emit('move-branch', node, idx, 1)"
              >
                ↓
              </button>
              <button
                type="button"
                class="cf-mini-btn cf-mini-btn--danger"
                :disabled="node.settings.branches.length <= 1"
                title="删除分支"
                @click="$emit('drop-branch', node, idx, b.id)"
              >
                ×
              </button>
            </div>
          </div>

          <div
            v-if="node.type === 'weight'"
            class="cf-inline-row nodrag nopan nowheel"
          >
            <span class="cf-inline-lbl">权重</span>
            <input
              type="number"
              min="0"
              class="cf-input"
              v-model.number="b.weight"
            />
          </div>

          <div
            v-else-if="numeric.includes(node.type)"
            class="cf-inline-row nodrag nopan nowheel"
          >
            <InlineSelect v-model="b.op" compact :items="opItems" />
            <input
              type="number"
              min="0"
              step="1"
              class="cf-input cf-input--num"
              v-model.number="b.value"
            />
            <template v-if="b.op === 'range'">
              <span class="cf-inline-lbl">~</span>
              <input
                type="number"
                min="0"
                step="1"
                class="cf-input cf-input--num"
                v-model.number="b.max"
              />
            </template>
          </div>

          <template v-else>
            <div class="cf-inline-row nodrag nopan nowheel">
              <InlineSelect v-model="b.mode" compact :items="modeItems" />
              <input
                type="text"
                class="cf-input"
                :list="
                  suggestions[node.type]?.length
                    ? `sug-${node.type}`
                    : undefined
                "
                :placeholder="
                  node.type === 'keyword' ? '输入词按回车' : '输入值按回车'
                "
                @keydown.enter.prevent="addBranchToken(b, $event)"
                @blur="addBranchToken(b, $event)"
              />
            </div>
            <div v-if="b.values?.length" class="cf-tags nodrag nopan">
              <span
                v-for="(val, vi) in b.values"
                :key="val + vi"
                class="cf-tag"
              >
                {{ val }}
                <button type="button" @click="b.values.splice(vi, 1)">×</button>
              </span>
            </div>
          </template>

          <Handle
            type="source"
            :id="b.id"
            :position="Position.Right"
            class="cf-handle-out"
          />
        </div>

        <div class="cf-branch-footer nodrag nopan">
          <button
            type="button"
            class="cf-add-branch"
            @click="$emit('add-branch', node)"
          >
            ＋ 添加分支
          </button>
        </div>

        <div
          v-if="node.type !== 'weight'"
          class="cf-port-row cf-port-row--other"
        >
          <span>其他 / 未匹配</span>
          <Handle
            type="source"
            id="other"
            :position="Position.Right"
            class="cf-handle-out"
          />
        </div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed } from "vue";
import { Handle, Position } from "@vue-flow/core";
import InlineSelect from "./InlineSelect.vue";
import { numeric, operations } from "./routeGraph.mjs";

const props = defineProps({
  node: { type: Object, required: true },
  ports: { type: Array, default: () => [] },
  title: { type: String, required: true },
  options: { type: Array, default: () => [] },
  suggestions: { type: Object, default: () => ({}) },
  active: Boolean,
  visited: Boolean,
});

defineEmits(["remove", "add-branch", "move-branch", "drop-branch"]);

const opItems = Object.entries(operations).map(([value, title]) => ({
  value,
  title,
}));
const modeItems = [
  { value: "any", title: "任一" },
  { value: "all", title: "全部" },
  { value: "none", title: "不包含" },
];

const isCompact = computed(() =>
  ["start", "has_refs", "edit", "gif"].includes(props.node.type),
);

const roleClass = computed(() => {
  const t = props.node.type;
  if (t === "start") return "role-start";
  if (t === "model") return "role-model";
  if (t === "reject") return "role-reject";
  if (t === "weight") return "role-split";
  return "role-judge";
});

function optionTitle(mid) {
  return props.options.find((o) => o.value === mid)?.title || mid;
}

function weightPercent(b) {
  const total = (props.node.settings?.branches || []).reduce(
    (sum, item) => sum + (Number(item.weight) || 0),
    0,
  );
  return (((Number(b.weight) || 0) * 100) / (total || 1)).toFixed(1) + "%";
}

function addModelCandidate(val) {
  if (val && !props.node.settings.models.includes(val)) {
    props.node.settings.models.push(val);
  }
}

function moveModel(idx, delta) {
  const list = props.node.settings.models;
  const target = idx + delta;
  if (target < 0 || target >= list.length) return;
  list.splice(target, 0, ...list.splice(idx, 1));
}

function addBranchToken(b, event) {
  const raw = String(event.target.value || "").trim();
  if (!raw) return;
  const parts = raw
    .split(/[,\uFF0C\u3001]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  for (const token of parts) {
    if (!b.values.includes(token)) b.values.push(token);
  }
  event.target.value = "";
}
</script>

<style scoped>
.cf-node {
  width: 282px;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
  border: 1px solid var(--stats-border);
  border-radius: 12px;
  box-shadow: 0 4px 16px rgba(15, 23, 42, 0.08);
  font-size: 13px;
}

.cf-node--compact {
  width: 196px;
}

.cf-node--active,
.cf-node--visited {
  outline: 2px solid rgb(var(--v-theme-primary));
}

.cf-node__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 11px 11px 0 0;
  background: rgba(var(--v-theme-primary), 0.11);
  font-weight: 700;
  cursor: grab;
}

.cf-node.role-model .cf-node__head {
  background: rgba(var(--v-theme-success), 0.14);
}

.cf-node.role-reject .cf-node__head {
  background: rgba(var(--v-theme-error), 0.13);
}

.cf-node.role-split .cf-node__head {
  background: rgba(var(--v-theme-warning), 0.16);
}

.cf-node__title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cf-icon-btn {
  width: 22px;
  height: 22px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
  line-height: 1;
  opacity: 0.7;
  cursor: pointer;
}

.cf-icon-btn:hover {
  opacity: 1;
  background: rgba(var(--v-theme-error), 0.16);
  color: rgb(var(--v-theme-error));
}

.cf-node__body {
  padding: 6px 0 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cf-port-row {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding: 5px 14px;
  min-height: 30px;
  font-size: 13px;
}

.cf-port-row--other {
  border-top: 1px dashed var(--stats-border);
  margin-top: 2px;
  color: var(--stats-muted);
}

.cf-field {
  padding: 4px 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cf-toggles {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 2px 10px 4px;
  font-size: 12px;
}

.cf-check {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
  user-select: none;
}

.cf-branch {
  position: relative;
  margin: 0 8px;
  padding: 7px 12px 7px 8px;
  border-radius: 8px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cf-branch__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
}

.cf-branch__label {
  font-size: 12px;
  font-weight: 600;
  color: var(--stats-muted);
}

.cf-branch__ops {
  display: flex;
  align-items: center;
  gap: 2px;
}

.cf-inline-row {
  display: flex;
  align-items: center;
  gap: 5px;
}

.cf-inline-lbl {
  font-size: 12px;
  color: var(--stats-muted);
  flex-shrink: 0;
}

.cf-input {
  width: 100%;
  min-width: 0;
  padding: 5px 8px;
  border-radius: 7px;
  border: 1px solid var(--stats-border);
  background: rgb(var(--v-theme-surface));
  color: inherit;
  font-size: 12.5px;
  outline: none;
}

.cf-input:focus {
  border-color: rgb(var(--v-theme-primary));
}

.cf-input--num {
  width: 60px;
  flex-shrink: 0;
}

.cf-textarea {
  resize: vertical;
  min-height: 54px;
}

.cf-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.cf-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: 6px;
  font-size: 12px;
  background: rgba(var(--v-theme-primary), 0.12);
  color: rgb(var(--v-theme-primary));
  max-width: 100%;
  overflow-wrap: anywhere;
}

.cf-tag button {
  font-size: 13px;
  line-height: 1;
  cursor: pointer;
  opacity: 0.75;
}

.cf-tag button:hover {
  opacity: 1;
}

.cf-model-item {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 6px;
  border-radius: 7px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
}

.cf-model-item__idx {
  width: 16px;
  text-align: center;
  font-size: 11px;
  font-weight: 700;
  color: var(--stats-muted);
}

.cf-model-item__name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12.5px;
}

.cf-mini-btn {
  width: 20px;
  height: 20px;
  border-radius: 5px;
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  opacity: 0.75;
}

.cf-mini-btn:hover:not(:disabled) {
  opacity: 1;
  background: rgba(var(--v-theme-on-surface), 0.08);
}

.cf-mini-btn:disabled {
  opacity: 0.25;
  cursor: default;
}

.cf-mini-btn--danger:hover:not(:disabled) {
  color: rgb(var(--v-theme-error));
  background: rgba(var(--v-theme-error), 0.12);
}

.cf-branch-footer {
  padding: 0 8px;
}

.cf-add-branch {
  width: 100%;
  padding: 5px 8px;
  border-radius: 7px;
  border: 1px dashed var(--stats-border-strong);
  font-size: 12.5px;
  color: rgb(var(--v-theme-primary));
  cursor: pointer;
}

.cf-add-branch:hover {
  background: rgba(var(--v-theme-primary), 0.08);
}

.cf-node :deep(.vue-flow__handle) {
  background: rgb(var(--v-theme-primary));
  width: 12px;
  height: 12px;
  border: 2px solid rgb(var(--v-theme-surface));
}

.cf-node :deep(.cf-handle-in) {
  top: 20px;
  left: -6px;
}

.cf-node :deep(.cf-handle-out) {
  top: 50%;
  right: -6px;
}

.cf-branch :deep(.cf-handle-out) {
  right: -14px;
}
</style>
