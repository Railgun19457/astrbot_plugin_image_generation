<template>
  <div class="cfg-stack">
    <!-- Route Card List View (Unified with Provider & Model Cards) -->
    <section v-if="!editing || !graph" class="stat-card panel-card">
      <div class="card-head">
        <div>
          <h2 class="section-title">自动路由</h2>
        </div>
        <v-btn
          color="primary"
          variant="flat"
          rounded="lg"
          prepend-icon="$plus"
          @click="openAdd"
        >
          新增自动路由
        </v-btn>
      </div>

      <div v-if="routeEntries.length" class="route-global-bar mb-4">
        <FormField
          kind="select"
          label="自动 / auto 指向"
          :items="routeSelectItems"
          v-model="routing.default_route"
          hide-details
          class="route-global-bar__select"
        />
        <div class="route-global-bar__switch">
          <span>指令显示选模结果</span>
          <v-switch
            v-model="routing.show_route"
            color="primary"
            inset
            hide-details
            class="flex-grow-0"
          />
        </div>
      </div>

      <div v-if="!routeEntries.length" class="empty-state centered">
        尚未配置自动路由策略，点击右上角「新增自动路由」创建默认分流策略。
      </div>

      <div v-else class="provider-grid">
        <div
          v-for="[routeId, route] in routeEntries"
          :key="routeId"
          class="provider-card"
        >
          <div class="provider-card__head">
            <div class="provider-card__title-wrap">
              <div
                class="provider-card__name text-truncate"
                :title="route.display_name || routeId"
              >
                {{ route.display_name || routeId }}
              </div>
              <span
                class="provider-card__type"
                :class="{
                  'provider-card__type--muted':
                    routing.default_route !== routeId,
                }"
              >
                {{
                  routing.default_route === routeId
                    ? `默认 auto · ${routeId}`
                    : routeId
                }}
              </span>
            </div>

            <div class="provider-card__actions">
              <v-btn
                size="small"
                variant="tonal"
                color="primary"
                prepend-icon="$edit"
                @click="editing = routeId"
              >
                编辑
              </v-btn>
              <v-btn
                icon="$copy"
                size="small"
                variant="text"
                title="复制路由"
                @click="duplicateRoute(routeId)"
              />
              <DeleteButton
                label="删除"
                :disabled="routeLinks(routeId).length > 0"
                :confirm="`删除路由 ${route.display_name || routeId}？`"
                @remove="removeRoute(routeId)"
              />
            </div>
          </div>

          <div class="provider-card__meta">
            <span>
              <v-icon icon="$layers" size="16" />
              {{ route.nodes?.length || 0 }} 个节点 ·
              {{ route.edges?.length || 0 }} 条连线
            </span>
            <span>
              兜底：{{
                route.fallback ? modelLabel(config, route.fallback) : "无"
              }}
            </span>
            <span v-if="routeLinks(routeId).length">
              {{ routeLinks(routeId).length }} 处引用
            </span>
          </div>

          <div v-if="routeModels(route).length" class="provider-card__models">
            <span
              v-for="m in routeModels(route).slice(0, 5)"
              :key="m"
              class="model-chip"
            >
              {{ modelLabel(config, m) }}
            </span>
            <span
              v-if="routeModels(route).length > 5"
              class="model-chip model-chip--more"
            >
              +{{ routeModels(route).length - 5 }}
            </span>
          </div>
        </div>
      </div>
    </section>

    <!-- Dedicated Route Canvas Editor View -->
    <template v-else>
      <section class="stat-card panel-card route-editor-head">
        <div class="route-head-top">
          <div class="route-head-left">
            <v-btn
              variant="tonal"
              rounded="lg"
              prepend-icon="$arrowLeft"
              @click="editing = ''"
            >
              返回列表
            </v-btn>
            <h2 class="section-title">
              {{ graph.display_name || editing }}
            </h2>
            <span
              class="provider-card__type mt-0"
              :class="{
                'provider-card__type--muted': routing.default_route !== editing,
              }"
            >
              {{
                routing.default_route === editing
                  ? `默认 auto · ${editing}`
                  : editing
              }}
            </span>
          </div>

          <div class="route-head-actions">
            <v-btn
              v-if="routing.default_route !== editing"
              size="small"
              variant="tonal"
              color="primary"
              @click="routing.default_route = editing"
            >
              设为默认 auto
            </v-btn>
            <RefMenu :items="currentLinks" @jump="$emit('jump', $event)" />
            <DeleteButton
              label="删除路由"
              :disabled="currentLinks.length > 0"
              :confirm="`删除路由 ${graph.display_name || editing}？`"
              @remove="removeRoute(editing)"
            />
          </div>
        </div>

        <div class="cfg-grid mt-4">
          <FormField
            kind="text-field"
            label="路由名称"
            density="compact"
            hide-details
            v-model="graph.display_name"
          />
          <ModelSelector
            :options="options"
            label="兜底模型"
            placeholder="无匹配时返回错误"
            density="compact"
            v-model="graph.fallback"
          />
        </div>
      </section>

      <RouteCanvas
        :key="editing"
        :config="config"
        :route-id="editing"
        :options="options"
        :graph="graph"
        @replace="routing.routes[editing] = $event"
      />
    </template>

    <!-- Add Route Dialog (Single Default Preset Strategy) -->
    <v-dialog v-model="adding" max-width="460">
      <v-card class="ig-dialog-card">
        <v-card-title>新增自动路由</v-card-title>
        <v-card-text class="cfg-stack">
          <FormField
            kind="text-field"
            label="路由 ID"
            v-model.trim="id"
            placeholder="例如 default"
            :error-messages="
              id && !ok ? '仅使用不重复的文字、数字、下划线或短横线' : ''
            "
            @keydown.enter="add"
          />
          <FormField
            kind="text-field"
            label="显示名称"
            v-model.trim="name"
            placeholder="例如 通用分流路由"
            @keydown.enter="add"
          />
          <div class="text-caption text-medium-emphasis">
            将默认创建「文生图 / 图生图」分流起点，可在画布中自由增删节点和连线。
          </div>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="adding = false">取消</v-btn>
          <v-btn color="primary" variant="flat" :disabled="!ok" @click="add">
            创建并编辑
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { ref, computed, watch } from "vue";
import { graphFor } from "./routeGraph.mjs";
import {
  references,
  modelGroups,
  modelLabel,
} from "../../composables/modelCatalog.mjs";
import ModelSelector from "../common/ModelSelector.vue";
import DeleteButton from "../common/DeleteButton.vue";
import RefMenu from "./RefMenu.vue";
import RouteCanvas from "./RouteCanvas.vue";

defineEmits(["jump"]);
const props = defineProps({ config: Object, sessions: Array });
const routing = computed(() => props.config.model_routing);
const adding = ref(false),
  id = ref(""),
  name = ref(""),
  editing = ref("");

const routeEntries = computed(() => Object.entries(routing.value.routes || {}));
const routeSelectItems = computed(() =>
  routeEntries.value.map(([value, r]) => ({
    value,
    title: r.display_name ? `${r.display_name} · ${value}` : value,
  })),
);

watch(
  routeEntries,
  (entries) => {
    if (editing.value && !entries.some(([k]) => k === editing.value)) {
      editing.value = "";
    }
  },
  { immediate: true },
);

const graph = computed(() =>
  editing.value && Object.hasOwn(routing.value.routes || {}, editing.value)
    ? routing.value.routes[editing.value]
    : null,
);

const ok = computed(
  () =>
    /^[\p{L}\d_-]{1,64}$/u.test(id.value) &&
    !(id.value in (routing.value.routes || {})) &&
    !routeEntries.value.some(
      ([k]) => k.toLowerCase() === id.value.toLowerCase(),
    ),
);

const options = computed(() =>
  modelGroups(props.config)
    .filter((g) => g.channels.some((c) => c.enabled))
    .map((g) => ({
      value: g.id,
      title: g.defaults.display_name || g.id,
      aliases: g.defaults.aliases,
    })),
);

function routeLinks(routeId) {
  return references(props.config, props.sessions).filter(
    (r) => r.value === "@route/" + routeId,
  );
}

const currentLinks = computed(() =>
  editing.value ? routeLinks(editing.value) : [],
);

function routeModels(route) {
  const seen = new Set();
  for (const n of route.nodes || []) {
    if (n.type === "model") {
      for (const m of n.settings?.models || []) if (m) seen.add(m);
    }
  }
  return [...seen];
}

function openAdd() {
  id.value = routeEntries.value.length ? "" : "default";
  name.value = routeEntries.value.length ? "" : "默认路由";
  adding.value = true;
}

function add() {
  if (!ok.value) return;
  routing.value.routes[id.value] = graphFor("has_refs", name.value || id.value);
  routing.value.default_route ||= id.value;
  editing.value = id.value;
  adding.value = false;
  id.value = "";
  name.value = "";
}

function duplicateRoute(routeId) {
  const src = routing.value.routes[routeId];
  if (!src) return;
  let copyId = `${routeId}_copy`;
  const existing = new Set(
    Object.keys(routing.value.routes).map((k) => k.toLowerCase()),
  );
  for (let i = 2; existing.has(copyId.toLowerCase()); i += 1) {
    copyId = `${routeId}_copy_${i}`;
  }
  const cloned = JSON.parse(JSON.stringify(src));
  cloned.display_name = (src.display_name || routeId) + " 副本";
  routing.value.routes[copyId] = cloned;
}

function removeRoute(routeId) {
  if (routeLinks(routeId).length) return;
  delete routing.value.routes[routeId];
  if (editing.value === routeId) editing.value = "";
  if (routing.value.default_route === routeId) {
    routing.value.default_route = Object.keys(routing.value.routes)[0] || "";
  }
}
</script>

<style scoped>
.route-global-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  padding: 12px 16px;
  border-radius: 14px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
}

.route-global-bar__select {
  min-width: min(100%, 260px);
  flex: 1 1 260px;
  max-width: 420px;
}

.route-global-bar__switch {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
  font-weight: 500;
}

.route-editor-head {
  padding: 16px 20px;
}

.route-head-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.route-head-left {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  min-width: 0;
}

.route-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
