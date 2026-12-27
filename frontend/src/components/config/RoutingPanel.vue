<template>
  <div class="cfg-stack">
    <RouteEditor
      v-if="page === 'auto'"
      :config="config"
      :sessions="sessions"
      @jump="$emit('jump', $event)"
    />
    <template v-else-if="page === 'routing'">
      <section class="stat-card panel-card">
        <h2 class="section-title mb-4">默认模型</h2>
        <ModelSelector
          v-model="config.generation.model"
          :config="config"
          label="默认模型、指定供应商或自动路由"
          placeholder="首个可用模型"
        />
      </section>
    </template>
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
              <HelpTip text="当前供应商失败后，自动尝试同一逻辑模型下的其他可用供应商。" />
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
              <HelpTip text="当前模型不可用或全部供应商失败后，按回退顺序尝试备用模型。" />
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

      <!-- Card 2: Error Policy Table & Collapsible Advanced Stop Rules -->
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

      <!-- Card 3: Fallback Order -->
      <section v-if="routing.enable_fallback_models" class="stat-card panel-card">
        <div class="card-head compact">
          <h2 class="section-title">回退模型顺序</h2>
        </div>

        <OrderedModels
          v-model="routing.fallback_models"
          :options="channels"
          label="全局备用模型"
        />

        <v-expansion-panels variant="accordion" class="mt-4 policy-advanced">
          <v-expansion-panel>
            <v-expansion-panel-title>
              <span>单模型专属回退链</span>
              <span
                v-if="Object.keys(routing.model_fallbacks).length"
                class="text-caption text-medium-emphasis ml-2"
              >
                · {{ Object.keys(routing.model_fallbacks).length }} 条
              </span>
            </v-expansion-panel-title>
            <v-expansion-panel-text>
              <div class="cfg-stack pt-2">
                <ModelSelector
                  v-model="source"
                  :options="modelOptions(config, true)"
                  label="选择主供应商模型"
                  placeholder="选择要配置专属回退的供应商模型"
                />
                <OrderedModels
                  v-if="source"
                  :options="channels.filter((o) => o.value !== source)"
                  :model-value="routing.model_fallbacks[source] || []"
                  label="专属备用模型顺序"
                  @update:model-value="setChain"
                />
                <div
                  v-for="(targets, key) in routing.model_fallbacks"
                  :key="key"
                  class="fallback-row"
                >
                  <v-btn color="primary" variant="text" @click="source = key">
                    {{ modelLabel(config, key) }}
                  </v-btn>
                  <span class="fallback-row__chain">
                    {{ targets.map((t) => modelLabel(config, t)).join(" → ") }}
                  </span>
                  <DeleteButton
                    label="删除"
                    @remove="delete routing.model_fallbacks[key]"
                  />
                </div>
              </div>
            </v-expansion-panel-text>
          </v-expansion-panel>
        </v-expansion-panels>
      </section>
    </template>
  </div>
</template>
<script setup>
import { computed, ref } from "vue";
import { modelLabel, modelOptions } from "../../composables/modelCatalog.mjs";
import ModelSelector from "../common/ModelSelector.vue";
import DeleteButton from "../common/DeleteButton.vue";
import HelpTip from "../common/HelpTip.vue";
import ConfigField from "./ConfigField.vue";
import OrderedModels from "./OrderedModels.vue";
import RouteEditor from "./RouteEditor.vue";

defineEmits(["jump"]);
const props = defineProps({ config: Object, sessions: Array, page: String });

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
const source = ref("");
function setChain(items) {
  if (items.length) routing.value.model_fallbacks[source.value] = items;
  else delete routing.value.model_fallbacks[source.value];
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

.fallback-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid var(--stats-border);
  background: var(--stats-card);
}

.fallback-row__chain {
  flex: 1;
  min-width: 140px;
  font-size: 13.5px;
  overflow-wrap: anywhere;
}
</style>
