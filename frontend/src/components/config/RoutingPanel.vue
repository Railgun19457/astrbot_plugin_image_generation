<template>
  <div class="cfg-stack">
    <!-- Tab 1: Model Routing (Default Model + Auto-Route Strategy Cards) -->
    <template v-if="page === 'routing' || page === 'auto'">
      <section v-if="!editingRoute" class="stat-card panel-card">
        <div class="card-head compact">
          <h2 class="section-title">默认模型</h2>
        </div>
        <ModelSelector
          v-model="config.generation.model"
          :config="config"
          label="全局默认模型、指定供应商或自动路由"
          placeholder="首个可用模型"
        />
      </section>

      <RouteEditor
        :config="config"
        :sessions="sessions"
        @jump="$emit('jump', $event)"
        @editing="editingRoute = $event"
      />
    </template>

    <!-- Tab 2: Retry & Fallback -->
    <template v-else>
      <!-- Card 1: Retry & Fallback Switches and Attempts -->
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <h2 class="section-title">
            重试与回退开关
            <HelpTip
              text="指令或模板指定供应商时锁定该供应商，仅指定模型时可切换同模型其他供应商。受理状态不明时强制停止重试。"
            />
          </h2>
        </div>

        <div class="switch-grid mb-5">
          <div class="retry-switch-card">
            <div class="retry-switch-card__title">
              跨供应商重试
              <HelpTip
                text="当前供应商失败后，自动尝试同一逻辑模型下的其他可用供应商。"
              />
            </div>
            <v-switch
              v-model="routing.enable_cross_channel_retry"
              color="primary"
              inset
              hide-details
              class="flex-grow-0"
            />
          </div>

          <div class="retry-switch-card">
            <div class="retry-switch-card__title">
              跨模型回退
              <HelpTip
                text="当前模型不可用或全部供应商失败后，按回退顺序尝试备用模型。"
              />
            </div>
            <v-switch
              v-model="routing.enable_fallback_models"
              color="primary"
              inset
              hide-details
              class="flex-grow-0"
            />
          </div>
        </div>

        <div class="cfg-grid">
          <ConfigField
            label="原供应商最多尝试次数（含首次）"
            description="单个供应商连续尝试的上限，1 表示不原地重试。"
          >
            <FormField
              kind="text-field"
              type="number"
              min="1"
              max="10"
              v-model.number="config.generation_runtime.max_retry_attempts"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="原地重试间隔（毫秒）"
            description="填 0 使用自动指数退避。"
          >
            <FormField
              kind="text-field"
              placeholder="0 使用自动退避"
              type="number"
              min="0"
              max="60000"
              v-model.number="config.generation_runtime.retry_interval_ms"
              hide-details
            />
          </ConfigField>

          <ConfigField
            v-if="
              routing.enable_fallback_models ||
              routing.enable_cross_channel_retry
            "
            label="最多尝试组合数"
            description="跨供应商/跨模型切换时最多尝试的不同渠道总数，0 表示不限制。"
          >
            <FormField
              kind="text-field"
              placeholder="0 表示不限制"
              v-model.number="routing.max_attempts"
              type="number"
              min="0"
              hide-details
            />
          </ConfigField>
        </div>
      </section>

      <!-- Card 2: Cross-Model Fallback Rules (Right Below the Switch!) -->
      <section
        v-if="routing.enable_fallback_models"
        class="stat-card panel-card"
      >
        <div class="card-head compact">
          <h2 class="section-title">
            跨模型回退规则
            <HelpTip
              text="匹配优先级：指定供应商专属回退 → 逻辑模型专属回退 → 全局默认回退顺序。"
            />
          </h2>
        </div>

        <!-- Global Default Fallback Order -->
        <div class="fallback-block">
          <div class="fallback-block__head">
            <h3 class="fallback-block__title">全局默认回退顺序</h3>
            <span class="text-caption text-medium-emphasis">
              未命中专属规则的模型按此顺序回退，支持拖动调整优先级
            </span>
          </div>
          <OrderedModels
            v-model="routing.fallback_models"
            :options="channels"
            label="添加全局备用模型"
          />
        </div>

        <v-divider class="my-5" />

        <!-- Per-Model Custom Fallback Rules (Multi-Rule Management) -->
        <div class="fallback-block">
          <div class="fallback-block__head">
            <div>
              <h3 class="fallback-block__title">
                指定模型专属回退
                <span
                  v-if="customFallbackEntries.length"
                  class="text-caption text-medium-emphasis ml-1"
                >
                  · {{ customFallbackEntries.length }} 条
                </span>
              </h3>
              <span class="text-caption text-medium-emphasis">
                可为任意逻辑模型或指定供应商单独配置回退顺序
              </span>
            </div>
            <v-btn
              color="primary"
              variant="tonal"
              rounded="lg"
              size="small"
              prepend-icon="$plus"
              @click="openRuleDialog()"
            >
              新增专属回退
            </v-btn>
          </div>

          <div
            v-if="!customFallbackEntries.length"
            class="fallback-empty text-medium-emphasis"
          >
            暂未配置专属回退规则，所有模型均使用上方全局默认回退顺序。
          </div>

          <div v-else class="fallback-rules">
            <div
              v-for="[sourceKey, targets] in customFallbackEntries"
              :key="sourceKey"
              class="fallback-rule-card"
            >
              <div class="fallback-rule-card__main">
                <div class="fallback-rule-card__source">
                  <strong>{{ modelLabel(config, sourceKey) }}</strong>
                  <span class="provider-card__type provider-card__type--muted mt-0">
                    {{ sourceKey.includes("/") ? "指定供应商" : "逻辑模型" }}
                  </span>
                </div>
                <div class="fallback-rule-card__chain">
                  <template v-for="(t, idx) in targets" :key="t + idx">
                    <span v-if="idx > 0" class="fallback-arrow">→</span>
                    <span class="model-chip">{{ modelLabel(config, t) }}</span>
                  </template>
                </div>
              </div>
              <div class="fallback-rule-card__actions">
                <v-btn
                  size="small"
                  variant="tonal"
                  color="primary"
                  prepend-icon="$edit"
                  @click="openRuleDialog(sourceKey)"
                >
                  编辑
                </v-btn>
                <DeleteButton
                  label="删除"
                  :confirm="`删除 ${modelLabel(config, sourceKey)} 的专属回退规则？`"
                  @remove="delete routing.model_fallbacks[sourceKey]"
                />
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- Card 3: Error Policy Table & Collapsible Advanced Stop Rules -->
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <h2 class="section-title">错误处理策略</h2>
        </div>

        <div class="policy-table-wrap">
          <v-table density="comfortable" class="policy-table">
            <thead>
              <tr>
                <th>错误类型</th>
                <th class="text-center">原供应商重试</th>
                <th class="text-center">换供应商</th>
                <th class="text-center">换模型</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="e in errors" :key="e.value">
                <td>{{ e.title }}</td>
                <td class="text-center">
                  <v-checkbox
                    v-if="e.value !== 'unavailable'"
                    color="primary"
                    hide-details
                    density="compact"
                    class="d-inline-flex"
                    :aria-label="e.title + '原地重试'"
                    v-model="config.generation_runtime.retry_errors"
                    :value="e.value"
                  />
                  <span v-else class="text-medium-emphasis">—</span>
                </td>
                <td class="text-center">
                  <v-checkbox
                    color="primary"
                    hide-details
                    density="compact"
                    class="d-inline-flex"
                    :aria-label="e.title + '换供应商'"
                    :disabled="!routing.enable_cross_channel_retry"
                    v-model="routing.failures"
                    :value="e.value"
                  />
                </td>
                <td class="text-center">
                  <v-checkbox
                    color="primary"
                    hide-details
                    density="compact"
                    class="d-inline-flex"
                    :aria-label="e.title + '换模型'"
                    :disabled="!routing.enable_fallback_models"
                    v-model="routing.model_failures"
                    :value="e.value"
                  />
                </td>
              </tr>
              <tr class="policy-table__locked">
                <td>参数错误、鉴权失败、审核拒绝或受理状态不明</td>
                <td colspan="3" class="text-center text-medium-emphasis">
                  强制停止，避免重复扣费或重复提交
                </td>
              </tr>
            </tbody>
          </v-table>
        </div>

        <v-expansion-panels variant="accordion" class="mt-4 policy-advanced">
          <v-expansion-panel>
            <v-expansion-panel-title>
              <span>高级停止条件（状态码与错误关键词）</span>
              <span
                v-if="stopRuleCount"
                class="text-caption text-medium-emphasis ml-2"
              >
                · {{ stopRuleCount }} 项
              </span>
            </v-expansion-panel-title>
            <v-expansion-panel-text>
              <div class="cfg-stack pt-2">
                <ConfigField
                  label="不可重试 HTTP 状态码"
                  description="命中这些 HTTP 状态码时停止原地重试（输入数字后按回车）。"
                >
                  <FormField
                    kind="combobox"
                    v-model="nonRetryableCodesModel"
                    placeholder="例如: 400, 401, 403"
                    multiple
                    chips
                    closable-chips
                    variant="outlined"
                    density="comfortable"
                    hide-details
                  />
                </ConfigField>

                <ConfigField
                  label="不可重试错误关键词"
                  description="错误文本包含任一关键词时停止原地重试。"
                >
                  <FormField
                    kind="combobox"
                    v-model="
                      config.generation_runtime.non_retryable_error_keywords
                    "
                    placeholder="输入关键词后按回车添加"
                    multiple
                    chips
                    closable-chips
                    variant="outlined"
                    density="comfortable"
                    hide-details
                  />
                </ConfigField>
              </div>
            </v-expansion-panel-text>
          </v-expansion-panel>
        </v-expansion-panels>
      </section>

      <!-- Add / Edit Per-Model Fallback Rule Dialog -->
      <v-dialog v-model="ruleDialog.open" max-width="580" scrollable>
        <v-card class="ig-dialog-card">
          <v-card-title>
            {{ ruleDialog.editingKey ? "编辑专属回退规则" : "新增专属回退规则" }}
          </v-card-title>
          <v-card-text class="cfg-stack">
            <ModelSelector
              v-model="ruleDialog.source"
              :options="availableSourceOptions"
              label="当此模型失败时（支持逻辑模型或指定供应商）"
              placeholder="选择主模型"
            />
            <OrderedModels
              v-model="ruleDialog.targets"
              :options="targetOptionsForDialog"
              label="依次回退到以下备用模型"
            />
          </v-card-text>
          <v-card-actions>
            <v-spacer />
            <v-btn variant="text" @click="ruleDialog.open = false">取消</v-btn>
            <v-btn
              color="primary"
              variant="flat"
              :disabled="!ruleDialog.source || !ruleDialog.targets.length"
              @click="saveRuleDialog"
            >
              保存规则
            </v-btn>
          </v-card-actions>
        </v-card>
      </v-dialog>
    </template>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import { modelLabel, modelOptions } from "../../composables/modelCatalog.mjs";
import ModelSelector from "../common/ModelSelector.vue";
import DeleteButton from "../common/DeleteButton.vue";
import HelpTip from "../common/HelpTip.vue";
import ConfigField from "./ConfigField.vue";
import OrderedModels from "./OrderedModels.vue";
import RouteEditor from "./RouteEditor.vue";

defineEmits(["jump"]);
const props = defineProps({ config: Object, sessions: Array, page: String });
const editingRoute = ref(false);

watch(
  () => props.page,
  () => {
    editingRoute.value = false;
  },
);

const nonRetryableCodesModel = computed({
  get: () =>
    (props.config.generation_runtime.non_retryable_status_codes || []).map(
      String,
    ),
  set: (val) => {
    props.config.generation_runtime.non_retryable_status_codes = (
      Array.isArray(val) ? val : []
    )
      .map((item) => Number.parseInt(String(item), 10))
      .filter((num) => Number.isFinite(num) && num >= 100);
  },
});

const stopRuleCount = computed(
  () =>
    (props.config.generation_runtime.non_retryable_status_codes || []).length +
    (props.config.generation_runtime.non_retryable_error_keywords || []).length,
);

const errors = [
  { title: "模型不可用", value: "unavailable" },
  { title: "请求限流", value: "limit" },
  { title: "连接或超时", value: "network" },
  { title: "服务异常", value: "server" },
  { title: "其他可回退错误", value: "other" },
];

const routing = computed(() => props.config.model_routing);
const channels = computed(() =>
  modelOptions(props.config).filter((o) => !o.route),
);
const customFallbackEntries = computed(() =>
  Object.entries(routing.value.model_fallbacks || {}),
);

const ruleDialog = reactive({
  open: false,
  editingKey: "",
  source: "",
  targets: [],
});

const availableSourceOptions = computed(() => {
  const taken = new Set(
    Object.keys(routing.value.model_fallbacks || {})
      .filter((k) => k !== ruleDialog.editingKey)
      .map((k) => k.toLowerCase()),
  );
  return channels.value.filter(
    (o) => !taken.has(String(o.value || "").toLowerCase()),
  );
});

const targetOptionsForDialog = computed(() =>
  channels.value.filter(
    (o) =>
      String(o.value || "").toLowerCase() !==
      String(ruleDialog.source || "").toLowerCase(),
  ),
);

watch(
  () => ruleDialog.source,
  (src) => {
    if (!src) return;
    ruleDialog.targets = ruleDialog.targets.filter(
      (t) => t.toLowerCase() !== src.toLowerCase(),
    );
  },
);

function openRuleDialog(existingKey = "") {
  ruleDialog.editingKey = existingKey;
  ruleDialog.source = existingKey;
  ruleDialog.targets = existingKey
    ? [...(routing.value.model_fallbacks?.[existingKey] || [])]
    : [];
  ruleDialog.open = true;
}

function saveRuleDialog() {
  if (!ruleDialog.source || !ruleDialog.targets.length) return;
  const map = { ...(routing.value.model_fallbacks || {}) };
  if (ruleDialog.editingKey && ruleDialog.editingKey !== ruleDialog.source) {
    delete map[ruleDialog.editingKey];
  }
  map[ruleDialog.source] = [...ruleDialog.targets];
  routing.value.model_fallbacks = map;
  ruleDialog.open = false;
}
</script>

<style scoped>
.switch-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  gap: 14px;
}

.retry-switch-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 14px 16px;
  border-radius: 14px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
}

.retry-switch-card__title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 14.5px;
  font-weight: 600;
}

.fallback-block {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.fallback-block__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.fallback-block__title {
  font-size: 15px;
  font-weight: 700;
  margin-bottom: 2px;
}

.fallback-empty {
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px dashed var(--stats-border);
  font-size: 13.5px;
}

.fallback-rules {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.fallback-rule-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 12px 16px;
  border-radius: 12px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
}

.fallback-rule-card__main {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1;
  min-width: 200px;
}

.fallback-rule-card__source {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 14.5px;
}

.fallback-rule-card__chain {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.fallback-arrow {
  color: var(--stats-muted);
  font-size: 13px;
}

.fallback-rule-card__actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.policy-table-wrap {
  border: 1px solid var(--stats-border);
  border-radius: 14px;
  overflow: hidden;
}

.policy-table {
  background: transparent;
}

.policy-table__locked td {
  background: rgba(var(--v-theme-on-surface), 0.025);
  font-size: 13px;
}

.policy-advanced :deep(.v-expansion-panel) {
  border: 1px solid var(--stats-border);
  border-radius: 14px !important;
  background: var(--stats-surface);
}

.policy-advanced :deep(.v-expansion-panel__shadow) {
  box-shadow: none;
}
</style>
