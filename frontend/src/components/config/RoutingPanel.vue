<template>
  <div class="cfg-stack">
    <template v-if="page==='auto'" >
      <section class="stat-card panel-card">
        <div class="card-head">
          <h2 class="section-title">自动路由</h2>
          <v-switch
            class="flex-grow-0"
            label="启用"
            v-model="routing.auto_route"
          />
        </div>
        <template v-if="routing.auto_route">
          <FormField
            kind="select"
            label="路由策略"
            v-model="routing.strategy"
            :items="[
              { title: '优先匹配提示词与模型标签', value: 'match' },
              { title: '仅按能力和优先级选择', value: 'priority' },
            ]"
          />
          <div class="cfg-grid mt-4">
            <v-switch
              v-model="routing.prefer_session"
              label="同分优先当前会话"
            /><v-switch v-model="routing.show_route" label="显示选模依据" />
          </div>
          <h3 class="mt-4 mb-2">候选模型</h3>
          <div class="d-flex flex-wrap ga-2">
            <span
              v-if="!candidates.length"
              class="text-medium-emphasis align-self-center"
              >请在模型配置中开启「参与自动路由」</span
            >
            <v-chip v-for="g in candidates" :key="g.id">{{ g.id }}</v-chip>
            <v-btn variant="text" color="primary" @click="$emit('models')"
              >管理模型</v-btn
            >
          </div>
        </template>
      </section>
      <RoutePreview v-if="routing.auto_route" :config="config" />
    </template>
    <template v-else-if="page==='routing'">
      <section class="stat-card panel-card">
        <h2 class="section-title mb-4">默认模型</h2>
        <ModelSelector
          v-model="config.generation.model"
          :config="config"
          label="模型或指定供应商"
          placeholder="首个可用模型"
        />
      </section></template><template v-else>
      <section class="stat-card panel-card">
        <h2 class="section-title mb-2">
          故障回退
          <HelpTip
            text="指令或模板指定供应商时锁定该供应商，仅指定模型时可切换同模型供应商。受理状态不明时停止重试。"
          />
        </h2>
        <div class="d-flex flex-wrap ga-4">
          <v-switch
            v-model="routing.enable_cross_channel_retry"
            label="跨供应商重试"
          />
          <v-switch
            v-model="routing.enable_fallback_models"
            label="跨模型回退"
          />
        </div>
        <div
          v-if="
            routing.enable_fallback_models || routing.enable_cross_channel_retry
          "
          class="cfg-grid my-4"
        >
          <FormField
            kind="text-field"
            label="最多尝试的供应商和模型组合数"
            placeholder="0 表示不限制"
            v-model.number="routing.max_attempts"
            type="number"
            min="0"
          />
          <FormField
            kind="select"
            label="允许回退的错误"
            :items="errors"
            multiple
            chips
            v-model="routing.failures"
          />
        </div>
        <template v-if="routing.enable_fallback_models">
          <h3 class="text-subtitle-1 mt-3 mb-2">全局回退顺序</h3>
          <OrderedModels
            v-model="routing.fallback_models"
            :options="channels"
            label="添加备用模型" />
          <template v-if="Object.keys(routing.model_fallbacks).length"
            ><h3 class="text-subtitle-1 mt-5 mb-2">
              专属回退
              <HelpTip text="有专属回退时使用该顺序，留空继承全局回退。" />
            </h3>
            <ModelSelector
              v-model="source"
              :options="modelOptions(config, true)"
              label="主供应商模型"
              placeholder="选择供应商模型"
            />
            <OrderedModels
              v-if="source"
              class="mt-3"
              :options="channels.filter((o) => o.value !== source)"
              :model-value="routing.model_fallbacks[source] || []"
              label="添加专属备用模型"
              @update:model-value="setChain"
            />
            <div
              v-for="(targets, key) in routing.model_fallbacks"
              :key="key"
              class="d-flex align-center ga-2 mt-3"
            >
              <v-btn color="primary" variant="text" @click="source = key">{{
                key
              }}</v-btn>
              <span
                class="text-body-2"
                style="overflow-wrap: anywhere; flex: 1"
                >{{ targets.join(" → ") }}</span
              >
              <DeleteButton
                label="删除专属回退"
                @remove="delete routing.model_fallbacks[key]"
              />
            </div> </template
        ></template>
      </section>
    </template>
  </div>
</template>
<script setup>
import { computed, ref } from "vue";
import { modelOptions, modelGroups } from "../../composables/modelCatalog.mjs";
import ModelSelector from "../common/ModelSelector.vue";
import DeleteButton from "../common/DeleteButton.vue";
import HelpTip from "../common/HelpTip.vue";
import OrderedModels from "./OrderedModels.vue";
import RoutePreview from "./RoutePreview.vue";
defineEmits(["models"]);
const props = defineProps({ config: Object, page: String });
const errors = [
  { title: "请求限流", value: "limit" },
  { title: "连接或超时", value: "network" },
  { title: "服务异常", value: "server" },
  { title: "其他可回退错误", value: "other" },
];
const candidates = computed(() =>
  modelGroups(props.config).filter((g) =>
    g.channels.some(
      (c) =>
        c.enabled &&
        (c.row.auto_select ?? g.defaults.auto_select) &&
        (c.row.selectable ?? g.defaults.selectable ?? true),
    ),
  ),
);

const routing = computed(() => props.config.model_routing);
const channels = computed(() => modelOptions(props.config));
const source = ref("");
function setChain(items) {
  if (items.length) routing.value.model_fallbacks[source.value] = items;
  else delete routing.value.model_fallbacks[source.value];
}
</script>
