<template>
  <div class="cfg-stack">
    <template v-if="section === 'routing'">
    <RoutePreview :config="config" />
    <!-- Failover Policy Switches -->
    <section class="stat-card panel-card">
      <div class="card-head compact">
        <div>
          <div class="eyebrow-label">Routing policy</div>
          <h2 class="section-title">
            自动选模与故障回退
          </h2>
          <p class="section-subtitle">
            {{
              t(
                "config.models.subtitle",
                "自动选模决定首个候选。失败后优先尝试同名渠道，其次按回退链尝试其他模型。",
              )
            }}
          </p>
        </div>
      </div>

      <div class="d-flex flex-wrap ga-4">
        <v-switch v-model="routing.auto_route" label="启用 /生图:自动" color="primary" hide-details />
        <v-switch v-if="routing.auto_route" v-model="routing.prefer_session" label="同分优先当前会话" color="primary" hide-details />
        <v-switch v-if="routing.auto_route" v-model="routing.show_route" label="显示自动选择依据" color="primary" hide-details />
      </div>
      <div class="policy-grid">
        <div class="setting-switch-card policy-card">
          <div class="setting-switch-card__text">
            <div class="policy-card__head">
              <v-icon icon="$swap" size="20" color="primary" />
              <span class="setting-switch-card__title">
                {{ t("config.models.crossChannelTitle", "同模型跨渠道重试") }}
              </span>
              <span class="policy-badge">
                {{ multiChannelGroups.length }} 组多渠道
              </span>
            </div>
            <div class="setting-switch-card__desc">
              {{
                t(
                  "config.models.crossChannelDesc",
                  "当前供应商请求失败后，自动按优先级尝试其他供应商中配置的同名模型。",
                )
              }}
            </div>
          </div>
          <v-switch
            v-model="routing.enable_cross_channel_retry"
            color="primary"
            inset
            hide-details
          />
        </div>

        <div class="setting-switch-card policy-card">
          <div class="setting-switch-card__text">
            <div class="policy-card__head">
              <v-icon icon="$fallback" size="20" color="primary" />
              <span class="setting-switch-card__title">
                {{ t("config.models.fallbackTitle", "失败自动回退模型") }}
              </span>
              <span class="policy-badge">
                {{ fallbackChain.length }} 个全局回退
              </span>
            </div>
            <div class="setting-switch-card__desc">
              {{
                t(
                  "config.models.fallbackDesc",
                  "主模型（及同模型跨渠道重试）均失败后，按回退链优先级自动切换到备用模型继续生成。",
                )
              }}
            </div>
          </div>
          <v-switch
            v-model="routing.enable_fallback_models"
            color="primary"
            inset
            hide-details
          />
        </div>
      </div>
    </section>

    <!-- Same-Model Cross-Channel Priority Groups -->
    <section
      v-if="routing.enable_cross_channel_retry"
      class="stat-card panel-card"
    >
      <div class="card-head compact">
        <div>
          <div class="eyebrow-label">Cross-Channel Retry</div>
          <h3 class="section-title">
            {{ t("config.models.multiChannelTitle", "同模型多渠道优先级") }}
          </h3>
          <p class="section-subtitle">
            {{
              t(
                "config.models.multiChannelDesc",
                "自动聚合在多个供应商中都配置了相同模型名的条目，拖动卡片即可调整跨渠道重试先后顺序。",
              )
            }}
          </p>
        </div>
      </div>

      <p class="section-subtitle">默认锁定指定渠道。勾选后，失败时可切换到其他供应商的同名兼容模型。</p>
      <div class="d-flex flex-wrap ga-4">
        <v-checkbox v-model="routing.same_model_sources" value="explicit" color="primary" label="手动指定模型" hide-details />
        <v-checkbox v-model="routing.same_model_sources" value="template" color="primary" label="模板绑定模型" hide-details />
      </div>
      <div v-if="!multiChannelGroups.length" class="hint-banner">
        <v-icon icon="$swap" size="20" />
        <span>
          {{
            t(
              "config.models.noMultiChannel",
              "当前尚未检测到跨供应商同名模型。当 2 个及以上供应商配置了相同名称的模型时，会自动出现在这里并支持拖动排序。",
            )
          }}
        </span>
      </div>

      <div v-else class="channel-groups">
        <div
          v-for="group in multiChannelGroups"
          :key="group.modelName"
          class="channel-group"
        >
          <div class="channel-group__head">
            <div class="channel-group__title">
              <span class="mono channel-group__model">{{ group.modelName }}</span>
              <span class="policy-badge">{{ group.channels.length }} 个渠道</span>
            </div>
            <div class="channel-group__flow">
              {{ group.channels.map((item) => item.providerName).join("  →  ") }}
            </div>
          </div>

          <div class="drag-list">
            <div
              v-for="(item, idx) in group.channels"
              :key="item.key"
              class="drag-row"
              :class="{
                'drag-row--dragging':
                  channelDrag.group === group.modelName &&
                  channelDrag.from === idx,
                'drag-row--over':
                  channelDrag.group === group.modelName &&
                  channelDrag.over === idx &&
                  channelDrag.from !== idx,
              }"
              draggable="true"
              @dragstart="onChannelDragStart(group.modelName, idx, $event)"
              @dragover.prevent="onChannelDragOver(group.modelName, idx)"
              @drop.prevent="onChannelDrop(group.modelName, idx)"
              @dragend="resetChannelDrag"
            >
              <span class="drag-handle" title="拖动调整顺序">
                <v-icon icon="$drag" size="18" />
              </span>
              <span class="rank-pill" :class="{ 'rank-pill--first': idx === 0 }">
                #{{ idx + 1 }}
              </span>
              <div class="drag-row__main">
                <div class="drag-row__title">
                  <span>{{ item.providerName }}</span>
                  <span class="type-pill">{{ item.templateTitle }}</span>
                </div>
                <div class="drag-row__meta">
                  <span class="mono">{{ item.key }}</span>
                </div>
              </div>
              <div class="drag-row__caps">
                <span
                  v-for="cap in item.capabilities"
                  :key="cap"
                  class="cap-pill"
                >
                  {{ cap }}
                </span>
              </div>
              <div class="drag-row__actions">
                <v-btn
                  icon="$arrowUp"
                  size="small"
                  variant="text"
                  :disabled="idx === 0"
                  title="上移"
                  @click="moveChannelInGroup(group.modelName, idx, idx - 1)"
                />
                <v-btn
                  icon="$arrowDown"
                  size="small"
                  variant="text"
                  :disabled="idx === group.channels.length - 1"
                  title="下移"
                  @click="moveChannelInGroup(group.modelName, idx, idx + 1)"
                />
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- Global Fallback Model Chain -->
    <section
      v-if="routing.enable_fallback_models"
      class="stat-card panel-card"
    >
      <div class="card-head compact">
        <div>
          <div class="eyebrow-label">Fallback Chain</div>
          <h3 class="section-title">
            {{ t("config.models.globalFallbackTitle", "全局回退模型链") }}
          </h3>
          <p class="section-subtitle">
            {{
              t(
                "config.models.globalFallbackDesc",
                "当主模型未配置专属回退时，按以下顺序依次尝试回退模型；支持拖动调整回退优先级。",
              )
            }}
          </p>
        </div>
      </div>

      <div class="fallback-add-bar">
        <v-select
          v-model="pendingFallbackModel"
          :items="addableFallbackOptions"
          placeholder="选择要添加到全局回退链的模型"
          variant="outlined"
          density="comfortable"
          hide-details
          prepend-inner-icon="$fallback"
          class="fallback-add-bar__select"
        />
        <v-btn
          color="primary"
          variant="tonal"
          height="44"
          rounded="lg"
          prepend-icon="$plus"
          :disabled="!pendingFallbackModel"
          @click="addGlobalFallback"
        >
          添加到回退链
        </v-btn>
      </div>

      <div v-if="!fallbackChain.length" class="hint-banner">
        <v-icon icon="$fallback" size="20" />
        <span>
          {{
            t(
              "config.models.emptyFallback",
              "尚未添加全局回退模型。可从上方下拉框添加一个或多个备用模型，并拖动调整回退顺序。",
            )
          }}
        </span>
      </div>

      <div v-else class="drag-list">
        <div
          v-for="(modelKey, idx) in fallbackChain"
          :key="modelKey"
          class="drag-row"
          :class="{
            'drag-row--dragging': fallbackDrag.from === idx,
            'drag-row--over':
              fallbackDrag.over === idx && fallbackDrag.from !== idx,
          }"
          draggable="true"
          @dragstart="onFallbackDragStart(idx, $event)"
          @dragover.prevent="onFallbackDragOver(idx)"
          @drop.prevent="onFallbackDrop(idx)"
          @dragend="resetFallbackDrag"
        >
          <span class="drag-handle" title="拖动调整回退顺序">
            <v-icon icon="$drag" size="18" />
          </span>
          <span class="rank-pill" :class="{ 'rank-pill--first': idx === 0 }">
            #{{ idx + 1 }}
          </span>
          <div class="drag-row__main">
            <div class="drag-row__title">
              <span class="mono">{{ modelKey }}</span>
              <span
                v-if="!allModelMap.has(modelKey)"
                class="status-tag status-tag--warn"
              >
                已失效
              </span>
            </div>
            <div
              v-if="allModelMap.get(modelKey)"
              class="drag-row__meta"
            >
              <span>{{ allModelMap.get(modelKey).providerName }}</span>
              <span>·</span>
              <span>{{ allModelMap.get(modelKey).templateTitle }}</span>
            </div>
          </div>
          <div class="drag-row__actions">
            <v-btn
              icon="$arrowUp"
              size="small"
              variant="text"
              :disabled="idx === 0"
              title="上移"
              @click="moveFallback(idx, idx - 1)"
            />
            <v-btn
              icon="$arrowDown"
              size="small"
              variant="text"
              :disabled="idx === fallbackChain.length - 1"
              title="下移"
              @click="moveFallback(idx, idx + 1)"
            />
            <v-btn
              icon="$delete"
              size="small"
              variant="text"
              color="error"
              title="移出回退链"
              @click="removeGlobalFallback(idx)"
            />
          </div>
        </div>
      </div>
    </section>

    </template>
    <template v-else>
    <!-- All Available Models (Drag-sortable Master List) -->
    <section class="stat-card panel-card">
      <div class="card-head">
        <div>
          <div class="eyebrow-label">All Models</div>
          <h3 class="section-title">
            {{ t("config.models.allTitle", "全部可用模型") }}
            <span class="count-tag">{{ orderedModels.length }}</span>
          </h3>
          <p class="section-subtitle">
            {{
              t(
                "config.models.allDesc",
                "拖动模型卡片可统一调整 /生图模型、顶部选择器与控制台中的展示顺序，并可设为全局默认或配置单模型专属回退。",
              )
            }}
          </p>
        </div>

        <v-btn
          v-if="routing.model_order?.length"
          variant="text"
          rounded="lg"
          prepend-icon="$reset"
          @click="resetModelOrder"
        >
          恢复默认顺序
        </v-btn>
      </div>

      <div class="model-toolbar">
        <v-text-field
          v-model="keyword"
          placeholder="搜索模型名称、供应商名称或适配器类型"
          prepend-inner-icon="$search"
          variant="outlined"
          density="comfortable"
          hide-details
          clearable
          class="model-toolbar__search"
        />
        <div v-if="providerFilterOptions.length > 2 || providerFilter !== 'all'" class="range-switch">
          <button
            v-for="opt in providerFilterOptions"
            :key="opt.value"
            type="button"
            class="range-chip"
            :class="{ active: providerFilter === opt.value }"
            @click="providerFilter = opt.value"
          >
            {{ opt.label }}
          </button>
        </div>
      </div>

      <div v-if="isFiltered && filteredModels.length" class="filter-drag-note">
        当前处于筛选视图，清空搜索与供应商筛选后即可拖动排序。
      </div>

      <div v-if="!filteredModels.length" class="empty-state centered">
        {{
          orderedModels.length
            ? "没有匹配的模型"
            : "尚未配置任何可用模型，请先前往“图像供应商”添加供应商与模型。"
        }}
      </div>

      <div v-else class="drag-list">
        <div
          v-for="(item, idx) in filteredModels"
          :key="item.key"
          class="drag-row model-row"
          :class="{
            'model-row--default': item.key === effectiveDefaultModel,
            'drag-row--dragging': !isFiltered && listDrag.from === idx,
            'drag-row--over':
              !isFiltered && listDrag.over === idx && listDrag.from !== idx,
          }"
          :draggable="!isFiltered"
          @dragstart="onListDragStart(idx, $event)"
          @dragover.prevent="onListDragOver(idx)"
          @drop.prevent="onListDrop(idx)"
          @dragend="resetListDrag"
        >
          <span
            class="drag-handle"
            :class="{ 'drag-handle--disabled': isFiltered }"
            :title="isFiltered ? '清空筛选后可拖动排序' : '拖动调整顺序'"
          >
            <v-icon icon="$drag" size="18" />
          </span>

          <span class="rank-pill">#{{ item.globalIndex + 1 }}</span>

          <div class="drag-row__main">
            <div class="drag-row__title">
              <span class="model-row__name mono">{{ item.modelName }}</span>
              <span class="type-pill">{{ item.provider.model_profiles?.[item.modelName] ? "本地覆盖" : item.provider.model_cache?.some(row => row.id === item.modelName) ? "远端发现" : "继承供应商" }}</span>
              <span class="provider-pill">{{ item.providerName }}</span>
              <span class="type-pill">{{ item.templateTitle }}</span>
              <span
                v-if="item.key === effectiveDefaultModel"
                class="status-tag status-tag--primary"
              >
                <v-icon icon="$star" size="14" />
                全局默认
              </span>
              <span
                v-if="routing.enable_cross_channel_retry && item.channelCount > 1"
                class="status-tag status-tag--info"
              >
                多渠道 ({{ item.channelCount }})
              </span>
              <span
                v-if="
                  routing.enable_fallback_models &&
                  perModelFallbackMap[item.key]?.length
                "
                class="status-tag status-tag--accent"
              >
                专属回退 ({{ perModelFallbackMap[item.key].length }})
              </span>
            </div>

            <div class="drag-row__caps mt-1">
              <span
                v-for="cap in item.capabilities"
                :key="cap"
                class="cap-pill"
              >
                {{ cap }}
              </span>
            </div>
          </div>

          <div class="drag-row__actions">
            <v-btn v-if="item.channelCount > 1" color="primary" variant="text" size="small" @click="compareModel=item.modelName">对比渠道</v-btn>
            <v-btn color="primary" variant="tonal" size="small" @click="selected = item; editing = true">模型设置</v-btn>
            <v-btn
              v-if="item.key !== effectiveDefaultModel"
              size="small"
              variant="text"
              color="primary"
              prepend-icon="$starOutline"
              @click="setDefaultModel(item.key)"
            >
              设为默认
            </v-btn>

            <div v-if="!isFiltered" class="reorder-btns">
              <v-btn
                icon="$arrowUp"
                size="small"
                variant="text"
                :disabled="idx === 0"
                title="上移"
                @click="moveModelInOrder(idx, idx - 1)"
              />
              <v-btn
                icon="$arrowDown"
                size="small"
                variant="text"
                :disabled="idx === orderedModels.length - 1"
                title="下移"
                @click="moveModelInOrder(idx, idx + 1)"
              />
            </div>

            <v-btn
              v-if="routing.enable_fallback_models"
              size="small"
              variant="tonal"
              prepend-icon="$fallback"
              @click="openPerModelEditor(item.key)"
            >
              {{
                perModelFallbackMap[item.key]?.length
                  ? `专属回退 (${perModelFallbackMap[item.key].length})`
                  : "回退策略"
              }}
            </v-btn>
          </div>
        </div>
      </div>
    </section>

    </template>
    <ChannelComparison v-if="compareModel" :model="compareModel" :providers="config.api_providers" @close="compareModel=''" />
    <v-dialog v-model="editing" max-width="820" scrollable>
      <v-card v-if="selected" class="ig-dialog-card">
        <div class="ig-dialog-head">
          <div><div class="eyebrow-label">{{ selected.providerName }}</div>
            <h3 class="ig-dialog-title">{{ selected.modelName }}</h3></div>
          <v-btn icon="$close" variant="text" aria-label="关闭" @click="editing = false" />
        </div>
        <v-card-text>
          <ModelProfile :form="selected.provider" :id="selected.modelName" />
        </v-card-text>
        <v-card-actions><v-spacer/><v-btn color="primary" variant="flat" @click="editing = false">完成编辑</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
    <!-- Per-Model Fallback Editor Dialog -->
    <v-dialog v-model="perModelEditor.open" max-width="660" scrollable>
      <v-card class="ig-dialog-card">
        <div class="ig-dialog-head">
          <div>
            <h3 class="ig-dialog-title">专属回退与容灾链</h3>
            <p class="ig-dialog-subtitle mono">{{ perModelEditor.sourceKey }}</p>
          </div>
          <v-btn
            icon="$close"
            variant="text"
            size="small"
            @click="perModelEditor.open = false"
          />
        </div>

        <v-card-text class="ig-dialog-body">
          <div class="cfg-stack">
            <!-- Effective Chain Preview -->
            <div class="chain-preview">
              <div class="chain-preview__label">当前生效容灾顺序预览</div>
              <div class="chain-preview__steps">
                <span class="chain-step chain-step--primary">
                  主模型 · {{ perModelEditor.sourceKey }}
                </span>
                <template
                  v-for="step in previewFailoverSteps"
                  :key="`${step.kind}:${step.key}`"
                >
                  <span class="chain-arrow">→</span>
                  <span
                    class="chain-step"
                    :class="
                      step.kind === 'cross_channel'
                        ? 'chain-step--channel'
                        : 'chain-step--fallback'
                    "
                  >
                    {{ step.kind === "cross_channel" ? "跨渠道" : "回退" }} ·
                    {{ step.key }}
                  </span>
                </template>
                <span
                  v-if="!previewFailoverSteps.length"
                  class="chain-preview__empty"
                >
                  （未启用或无可用容灾候选，失败后直接返回错误）
                </span>
              </div>
            </div>

            <ConfigField
              label="添加专属回退模型"
              description="配置后将优先于“全局回退模型链”生效；留空则自动沿用全局回退模型链。"
            >
              <div class="fallback-add-bar">
                <v-select
                  v-model="perModelEditor.pendingTarget"
                  :items="perModelAddableOptions"
                  placeholder="选择备用模型"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                  class="fallback-add-bar__select"
                />
                <v-btn
                  color="primary"
                  variant="tonal"
                  height="44"
                  rounded="lg"
                  prepend-icon="$plus"
                  :disabled="!perModelEditor.pendingTarget"
                  @click="addPerModelTarget"
                >
                  添加
                </v-btn>
              </div>
            </ConfigField>

            <div v-if="!perModelEditor.targets.length" class="hint-banner">
              <v-icon icon="$fallback" size="18" />
              <span>当前未配置专属回退，失败时将自动使用全局回退模型链。</span>
            </div>

            <div v-else class="drag-list">
              <div
                v-for="(targetKey, idx) in perModelEditor.targets"
                :key="targetKey"
                class="drag-row"
                :class="{
                  'drag-row--dragging': perModelDrag.from === idx,
                  'drag-row--over':
                    perModelDrag.over === idx && perModelDrag.from !== idx,
                }"
                draggable="true"
                @dragstart="onPerModelDragStart(idx, $event)"
                @dragover.prevent="onPerModelDragOver(idx)"
                @drop.prevent="onPerModelDrop(idx)"
                @dragend="resetPerModelDrag"
              >
                <span class="drag-handle" title="拖动调整回退顺序">
                  <v-icon icon="$drag" size="18" />
                </span>
                <span class="rank-pill">#{{ idx + 1 }}</span>
                <div class="drag-row__main">
                  <div class="drag-row__title mono">{{ targetKey }}</div>
                </div>
                <div class="drag-row__actions">
                  <v-btn
                    icon="$arrowUp"
                    size="small"
                    variant="text"
                    :disabled="idx === 0"
                    @click="movePerModelTarget(idx, idx - 1)"
                  />
                  <v-btn
                    icon="$arrowDown"
                    size="small"
                    variant="text"
                    :disabled="idx === perModelEditor.targets.length - 1"
                    @click="movePerModelTarget(idx, idx + 1)"
                  />
                  <v-btn
                    icon="$delete"
                    size="small"
                    variant="text"
                    color="error"
                    @click="perModelEditor.targets.splice(idx, 1)"
                  />
                </div>
              </div>
            </div>
          </div>
        </v-card-text>

        <v-card-actions class="ig-dialog-actions">
          <v-btn
            v-if="perModelEditor.targets.length"
            variant="text"
            color="error"
            @click="perModelEditor.targets = []"
          >
            清空专属回退
          </v-btn>
          <v-spacer />
          <v-btn variant="text" @click="perModelEditor.open = false">
            取消
          </v-btn>
          <v-btn color="primary" variant="tonal" @click="savePerModelEditor">
            确定
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from "vue";
import { t } from "../../i18n";
import ConfigField from "./ConfigField.vue";

import ChannelComparison from "./ChannelComparison.vue";
const compareModel=ref("");
import ModelProfile from "./ModelProfile.vue";
import RoutePreview from "./RoutePreview.vue";
const selected = ref(null);
const editing = ref(false);
const props = defineProps({
  section: String,
  initialProvider: String,
  config: { type: Object, required: true },
  schema: { type: Object, default: () => ({}) },
});

const keyword = ref("");
const providerFilter = ref(props.initialProvider || "all");
const pendingFallbackModel = ref("");

const listDrag = reactive({ from: -1, over: -1 });
const fallbackDrag = reactive({ from: -1, over: -1 });
const channelDrag = reactive({ group: "", from: -1, over: -1 });
const perModelDrag = reactive({ from: -1, over: -1 });

const perModelEditor = reactive({
  open: false,
  sourceKey: "",
  targets: [],
  pendingTarget: "",
});

const routing = computed(() => {
  if (!props.config.model_routing) {
    props.config.model_routing = {
      enable_cross_channel_retry: false,
      enable_fallback_models: false,
      fallback_models: [],
      model_order: [],
      model_fallbacks: [],
    };
  }
  return props.config.model_routing;
});

const templates = computed(
  () => props.schema?.api_providers?.templates || {},
);

function templateTitle(key) {
  return templates.value?.[key]?.name || key || "未知接口";
}

const rawModels = computed(() => {
  const list = [];
  const seen = new Set();
  for (const provider of props.config.api_providers || []) {
    const providerName = String(provider?.name || "").trim();
    const tplKey = String(provider?.__template_key || "").trim();
    const capabilities = Array.isArray(provider?.capability_options)
      ? provider.capability_options
      : [];
    for (const model of provider?.available_models || []) {
      const modelName = String(model || "").trim();
      if (!modelName) {
        continue;
      }
      const key = providerName ? `${providerName}/${modelName}` : modelName;
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      list.push({
        key,
        modelName, provider,
        providerName: providerName || "未命名供应商",
        templateKey: tplKey,
        templateTitle: templateTitle(tplKey),
        capabilities,
      });
    }
  }
  return list;
});

const channelCounts = computed(() => {
  const counts = {};
  for (const item of rawModels.value) {
    counts[item.modelName] = (counts[item.modelName] || 0) + 1;
  }
  return counts;
});

const orderedModels = computed(() => {
  const byKey = new Map(rawModels.value.map((item) => [item.key, item]));
  const result = [];
  const placed = new Set();
  for (const key of routing.value.model_order || []) {
    const found = byKey.get(key);
    if (found && !placed.has(key)) {
      placed.add(key);
      result.push(found);
    }
  }
  for (const item of rawModels.value) {
    if (!placed.has(item.key)) {
      placed.add(item.key);
      result.push(item);
    }
  }
  return result.map((item, idx) => ({
    ...item,
    globalIndex: idx,
    channelCount: channelCounts.value[item.modelName] || 1,
  }));
});

const allModelMap = computed(
  () => new Map(orderedModels.value.map((item) => [item.key, item])),
);

const effectiveDefaultModel = computed(() => {
  const explicit = String(props.config.generation?.model || "").trim();
  if (explicit && allModelMap.value.has(explicit)) {
    return explicit;
  }
  return orderedModels.value[0]?.key || "";
});

const multiChannelGroups = computed(() => {
  const groups = new Map();
  for (const item of orderedModels.value) {
    if (!groups.has(item.modelName)) {
      groups.set(item.modelName, []);
    }
    groups.get(item.modelName).push(item);
  }
  return [...groups.entries()]
    .filter(([, channels]) => channels.length >= 2)
    .map(([modelName, channels]) => ({ modelName, channels }));
});

const fallbackChain = computed(() => routing.value.fallback_models || []);

const addableFallbackOptions = computed(() => {
  const existing = new Set(fallbackChain.value);
  return orderedModels.value
    .map((item) => item.key)
    .filter((key) => !existing.has(key));
});

const providerFilterOptions = computed(() => {
  const names = [...new Set(orderedModels.value.map((item) => item.providerName))];
  return [
    { value: "all", label: `全部 (${orderedModels.value.length})` },
    ...names.map((name) => ({ value: name, label: name })),
  ];
});

const isFiltered = computed(
  () => Boolean((keyword.value || "").trim()) || providerFilter.value !== "all",
);

const filteredModels = computed(() => {
  const q = (keyword.value || "").trim().toLowerCase();
  return orderedModels.value.filter((item) => {
    if (
      providerFilter.value !== "all" &&
      item.providerName !== providerFilter.value
    ) {
      return false;
    }
    if (!q) {
      return true;
    }
    return [item.key, item.modelName, item.providerName, item.templateTitle]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });
});

const perModelFallbackMap = computed(() => {
  const map = {};
  if (routing.value.model_fallbacks && !Array.isArray(routing.value.model_fallbacks)) return { ...routing.value.model_fallbacks };
  for (const raw of routing.value.model_fallbacks || []) {
    if (typeof raw !== "string" || !raw.includes("=>")) {
      continue;
    }
    const [srcRaw, targetsRaw] = raw.split("=>", 2);
    const src = srcRaw.trim();
    const targets = targetsRaw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (src && targets.length) {
      map[src] = targets;
    }
  }
  return map;
});

function writePerModelFallbackMap(map) {
  routing.value.model_fallbacks = Object.entries(map)
    .filter(([src, targets]) => src && Array.isArray(targets) && targets.length)
    .map(([src, targets]) => `${src} => ${targets.join(", ")}`);
}

function reorderArray(items, fromIdx, toIdx) {
  if (
    fromIdx < 0 ||
    toIdx < 0 ||
    fromIdx >= items.length ||
    toIdx >= items.length ||
    fromIdx === toIdx
  ) {
    return items;
  }
  const next = [...items];
  const [moved] = next.splice(fromIdx, 1);
  next.splice(toIdx, 0, moved);
  return next;
}

function moveModelInOrder(fromIdx, toIdx) {
  const keys = orderedModels.value.map((item) => item.key);
  routing.value.model_order = reorderArray(keys, fromIdx, toIdx);
}

function resetModelOrder() {
  routing.value.model_order = [];
}

function setDefaultModel(modelKey) {
  props.config.generation.model = modelKey;
}

// Drag handlers for all-models list
function onListDragStart(idx, event) {
  if (isFiltered.value) {
    return;
  }
  listDrag.from = idx;
  listDrag.over = idx;
  event.dataTransfer.effectAllowed = "move";
}

function onListDragOver(idx) {
  if (listDrag.from >= 0) {
    listDrag.over = idx;
  }
}

function onListDrop(idx) {
  if (listDrag.from >= 0 && listDrag.from !== idx) {
    moveModelInOrder(listDrag.from, idx);
  }
  resetListDrag();
}

function resetListDrag() {
  listDrag.from = -1;
  listDrag.over = -1;
}

// Drag handlers for same-model cross-channel groups
function moveChannelInGroup(modelName, fromIdx, toIdx) {
  const group = multiChannelGroups.value.find((g) => g.modelName === modelName);
  if (!group) {
    return;
  }
  const currentGroupKeys = group.channels.map((c) => c.key);
  const reorderedGroupKeys = reorderArray(currentGroupKeys, fromIdx, toIdx);
  const fullOrder = orderedModels.value.map((item) => item.key);
  const slotIndices = [];
  fullOrder.forEach((key, index) => {
    if (currentGroupKeys.includes(key)) {
      slotIndices.push(index);
    }
  });
  slotIndices.forEach((slotIdx, i) => {
    fullOrder[slotIdx] = reorderedGroupKeys[i];
  });
  routing.value.model_order = fullOrder;
}

function onChannelDragStart(groupName, idx, event) {
  channelDrag.group = groupName;
  channelDrag.from = idx;
  channelDrag.over = idx;
  event.dataTransfer.effectAllowed = "move";
}

function onChannelDragOver(groupName, idx) {
  if (channelDrag.group === groupName && channelDrag.from >= 0) {
    channelDrag.over = idx;
  }
}

function onChannelDrop(groupName, idx) {
  if (
    channelDrag.group === groupName &&
    channelDrag.from >= 0 &&
    channelDrag.from !== idx
  ) {
    moveChannelInGroup(groupName, channelDrag.from, idx);
  }
  resetChannelDrag();
}

function resetChannelDrag() {
  channelDrag.group = "";
  channelDrag.from = -1;
  channelDrag.over = -1;
}

// Global fallback chain controls
function addGlobalFallback() {
  const target = pendingFallbackModel.value;
  if (!target) {
    return;
  }
  const next = [...fallbackChain.value];
  if (!next.includes(target)) {
    next.push(target);
    routing.value.fallback_models = next;
  }
  pendingFallbackModel.value = "";
}

function removeGlobalFallback(idx) {
  const next = [...fallbackChain.value];
  next.splice(idx, 1);
  routing.value.fallback_models = next;
}

function moveFallback(fromIdx, toIdx) {
  routing.value.fallback_models = reorderArray(
    fallbackChain.value,
    fromIdx,
    toIdx,
  );
}

function onFallbackDragStart(idx, event) {
  fallbackDrag.from = idx;
  fallbackDrag.over = idx;
  event.dataTransfer.effectAllowed = "move";
}

function onFallbackDragOver(idx) {
  if (fallbackDrag.from >= 0) {
    fallbackDrag.over = idx;
  }
}

function onFallbackDrop(idx) {
  if (fallbackDrag.from >= 0 && fallbackDrag.from !== idx) {
    moveFallback(fallbackDrag.from, idx);
  }
  resetFallbackDrag();
}

function resetFallbackDrag() {
  fallbackDrag.from = -1;
  fallbackDrag.over = -1;
}

// Per-model fallback modal
function openPerModelEditor(sourceKey) {
  perModelEditor.sourceKey = sourceKey;
  perModelEditor.targets = [...(perModelFallbackMap.value[sourceKey] || [])];
  perModelEditor.pendingTarget = "";
  perModelEditor.open = true;
}

const perModelAddableOptions = computed(() => {
  const excluded = new Set([perModelEditor.sourceKey, ...perModelEditor.targets]);
  return orderedModels.value
    .map((item) => item.key)
    .filter((key) => !excluded.has(key));
});

const previewFailoverSteps = computed(() => {
  const source = perModelEditor.sourceKey;
  if (!source) {
    return [];
  }
  const seen = new Set([source]);
  const steps = [];
  const sourceItem = allModelMap.value.get(source);

  if (routing.value.enable_cross_channel_retry && sourceItem) {
    for (const item of orderedModels.value) {
      if (item.modelName === sourceItem.modelName && !seen.has(item.key)) {
        seen.add(item.key);
        steps.push({ kind: "cross_channel", key: item.key });
      }
    }
  }

  if (routing.value.enable_fallback_models) {
    const fbList = perModelEditor.targets.length
      ? perModelEditor.targets
      : fallbackChain.value;
    for (const key of fbList) {
      if (!seen.has(key) && allModelMap.value.has(key)) {
        seen.add(key);
        steps.push({ kind: "fallback", key });
      }
    }
  }
  return steps;
});

function addPerModelTarget() {
  const target = perModelEditor.pendingTarget;
  if (target && !perModelEditor.targets.includes(target)) {
    perModelEditor.targets.push(target);
  }
  perModelEditor.pendingTarget = "";
}

function movePerModelTarget(fromIdx, toIdx) {
  perModelEditor.targets = reorderArray(perModelEditor.targets, fromIdx, toIdx);
}

function onPerModelDragStart(idx, event) {
  perModelDrag.from = idx;
  perModelDrag.over = idx;
  event.dataTransfer.effectAllowed = "move";
}

function onPerModelDragOver(idx) {
  if (perModelDrag.from >= 0) {
    perModelDrag.over = idx;
  }
}

function onPerModelDrop(idx) {
  if (perModelDrag.from >= 0 && perModelDrag.from !== idx) {
    movePerModelTarget(perModelDrag.from, idx);
  }
  resetPerModelDrag();
}

function resetPerModelDrag() {
  perModelDrag.from = -1;
  perModelDrag.over = -1;
}

function savePerModelEditor() {
  const nextMap = { ...perModelFallbackMap.value };
  if (perModelEditor.targets.length) {
    nextMap[perModelEditor.sourceKey] = [...perModelEditor.targets];
  } else {
    delete nextMap[perModelEditor.sourceKey];
  }
  writePerModelFallbackMap(nextMap);
  perModelEditor.open = false;
}
</script>

<style scoped>
.policy-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
}

.policy-card__head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.policy-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.channel-groups {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.channel-group {
  padding: 18px;
  border-radius: 16px;
  border: 1px solid var(--stats-border);
  background: rgba(var(--v-theme-on-surface), 0.02);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.channel-group__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.channel-group__title {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.channel-group__model {
  font-size: 15.5px;
  font-weight: 650;
  color: var(--stats-text);
}

.channel-group__flow {
  font-size: 13px;
  color: var(--stats-muted);
  font-weight: 500;
}

.fallback-add-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.fallback-add-bar__select {
  flex: 1 1 280px;
}

.model-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.model-toolbar__search {
  flex: 1 1 280px;
  max-width: 440px;
}

.filter-drag-note {
  margin-bottom: 12px;
  padding: 10px 14px;
  border-radius: 10px;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
  font-size: 13px;
  font-weight: 500;
}

.drag-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.drag-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 14px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    opacity 0.16s ease,
    box-shadow 0.16s ease;
}

.drag-row:hover {
  border-color: var(--stats-border-strong);
}

.drag-row--dragging {
  opacity: 0.52;
}

.drag-row--over {
  border-color: rgb(var(--v-theme-primary));
  box-shadow: 0 0 0 2px rgba(var(--v-theme-primary), 0.18);
}

.model-row--default {
  border-color: rgba(var(--v-theme-primary), 0.42);
  background: rgba(var(--v-theme-primary), 0.035);
}

.drag-handle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  color: var(--stats-subtle);
  cursor: grab;
  flex-shrink: 0;
}

.drag-handle:active {
  cursor: grabbing;
}

.drag-handle--disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.rank-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 34px;
  height: 26px;
  padding: 0 8px;
  border-radius: 8px;
  font-size: 12.5px;
  font-weight: 700;
  background: rgba(var(--v-theme-on-surface), 0.07);
  color: var(--stats-muted);
  flex-shrink: 0;
}

.rank-pill--first {
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.drag-row__main {
  flex: 1 1 220px;
  min-width: 0;
}

.drag-row__title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 14.5px;
  font-weight: 600;
  color: var(--stats-text);
}

.model-row__name {
  font-size: 15px;
  font-weight: 650;
  word-break: break-all;
}

.drag-row__meta {
  margin-top: 3px;
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--stats-muted);
}

.drag-row__caps {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.drag-row__actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  flex-shrink: 0;
  flex-wrap: wrap;
}

.reorder-btns {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.provider-pill,
.type-pill,
.cap-pill,
.status-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}

.provider-pill {
  background: rgba(var(--v-theme-on-surface), 0.08);
  color: var(--stats-text);
}

.type-pill {
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.cap-pill {
  background: rgba(var(--v-theme-on-surface), 0.055);
  color: var(--stats-muted);
  font-weight: 500;
}

.status-tag--primary {
  background: var(--stats-soft-strong);
  color: rgb(var(--v-theme-primary));
}

.status-tag--info {
  background: rgba(var(--v-theme-info), 0.14);
  color: rgb(var(--v-theme-secondary));
}

.status-tag--accent {
  background: var(--stats-success-soft);
  color: rgb(var(--v-theme-success));
}

.status-tag--warn {
  background: var(--stats-warning-soft);
  color: rgb(var(--v-theme-warning));
}

.chain-preview {
  padding: 16px 18px;
  border-radius: 14px;
  background: rgba(var(--v-theme-on-surface), 0.035);
  border: 1px solid var(--stats-border);
}

.chain-preview__label {
  font-size: 13px;
  font-weight: 600;
  color: var(--stats-muted);
  margin-bottom: 10px;
}

.chain-preview__steps {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.chain-step {
  display: inline-flex;
  align-items: center;
  padding: 5px 11px;
  border-radius: 10px;
  font-size: 12.5px;
  font-weight: 600;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.chain-step--primary {
  background: var(--stats-soft-strong);
  color: rgb(var(--v-theme-primary));
}

.chain-step--channel {
  background: rgba(var(--v-theme-info), 0.15);
  color: rgb(var(--v-theme-secondary));
}

.chain-step--fallback {
  background: var(--stats-success-soft);
  color: rgb(var(--v-theme-success));
}

.chain-arrow {
  color: var(--stats-subtle);
  font-weight: 700;
}

.chain-preview__empty {
  font-size: 13px;
  color: var(--stats-muted);
}

@media (max-width: 720px) {
  .drag-row {
    flex-wrap: wrap;
  }
}
</style>
