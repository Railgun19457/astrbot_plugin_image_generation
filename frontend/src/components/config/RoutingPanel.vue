<template>
  <div class="cfg-stack">
    <section class="stat-card panel-card">
      <h2 class="section-title mb-4">默认模型</h2>
      <ModelSelector
        v-model="config.generation.model"
        :config="config"
        label="默认生成渠道"
        placeholder="使用首个可用渠道"
        exact-only
      />
      <div class="d-flex flex-wrap mt-4 ga-4">
        <v-switch v-model="routing.auto_route" label="自动选模" />
        <v-switch
          v-if="routing.auto_route"
          v-model="routing.prefer_session"
          label="同分优先当前会话"
        />
        <v-switch
          v-if="routing.auto_route"
          v-model="routing.show_route"
          label="显示选模依据"
        />
      </div>
    </section>
    <section class="stat-card panel-card">
      <h2 class="section-title mb-2">
        故障回退
        <HelpTip
          text="指令或模板明确指定渠道时锁定该渠道。明确指定逻辑模型时仅切换同组渠道。受理状态不明时停止重试。"
        />
      </h2>
      <div class="d-flex flex-wrap ga-4">
        <v-switch
          v-model="routing.enable_cross_channel_retry"
          label="同模型切换渠道"
        />
        <v-switch v-model="routing.enable_fallback_models" label="跨模型回退" />
      </div>
      <template v-if="routing.enable_fallback_models">
        <h3 class="text-subtitle-1 mt-3 mb-2">全局回退顺序</h3>
        <OrderedModels
          v-model="routing.fallback_models"
          :options="channels"
          label="添加备用渠道"
        />
        <h3 class="text-subtitle-1 mt-5 mb-2">
          专属回退 <HelpTip text="有专属回退时使用该顺序，留空继承全局回退。" />
        </h3>
        <ModelSelector
          v-model="source"
          :options="channels"
          label="主渠道"
          placeholder="选择要设置的主渠道"
        />
        <OrderedModels
          v-if="source"
          class="mt-3"
          :options="channels.filter((o) => o.value !== source)"
          :model-value="routing.model_fallbacks[source] || []"
          label="添加专属备用渠道"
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
          <span class="text-body-2" style="overflow-wrap: anywhere; flex: 1">{{
            targets.join(" → ")
          }}</span>
          <DeleteButton
            label="删除专属回退"
            @remove="delete routing.model_fallbacks[key]"
          />
        </div>
      </template>
    </section>
    <RoutePreview :config="config" />
  </div>
</template>
<script setup>
import { computed, ref } from "vue";
import { modelOptions } from "../../composables/modelCatalog.mjs";
import ModelSelector from "../common/ModelSelector.vue";
import DeleteButton from "../common/DeleteButton.vue";
import HelpTip from "../common/HelpTip.vue";
import OrderedModels from "./OrderedModels.vue";
import RoutePreview from "./RoutePreview.vue";
const props = defineProps({ config: Object });
const routing = computed(() => props.config.model_routing);
const channels = computed(() => modelOptions(props.config, true));
const source = ref("");
function setChain(items) {
  if (items.length) routing.value.model_fallbacks[source.value] = items;
  else delete routing.value.model_fallbacks[source.value];
}
</script>
