<template>
  <div class="cfg-stack">
    <v-alert v-if="catalogError" type="warning" variant="tonal">{{ catalogError }}</v-alert>
    <template v-if="!current">
      <section class="stat-card panel-card">
        <div class="card-head">
          <div>
            <h2 class="section-title">模型管理</h2>
          </div>
          <v-btn
            color="primary"
            variant="flat"
            rounded="lg"
            prepend-icon="$plus"
            @click="startNaming()"
            >添加模型</v-btn
          >
        </div>

        <div class="cfg-grid mb-4">
          <FormField
            kind="text-field"
            v-model="query"
            label="搜索模型、别名或供应商"
            clearable
            hide-details
          />
          <FormField
            kind="select"
            v-model="filter"
            label="供应商"
            :items="config.providers.map((p) => p.name)"
            clearable
            hide-details
          />
        </div>

        <div v-if="!filtered.length" class="empty-state centered">
          {{ groups.length ? "没有匹配的模型" : "尚未接入模型" }}
          <v-btn variant="text" color="primary" @click="emit('providers')"
            >管理供应商</v-btn
          >
        </div>

        <div v-else class="provider-grid">
          <ManageCard
            v-for="group in filtered"
            :key="group.id"
            :title="group.defaults.display_name || group.id"
            :badge="
              group.channels.length
                ? `${group.channels.filter((c) => c.enabled).length} / ${group.channels.length} 个接入已启用`
                : '未接入供应商'
            "
            :badge-muted="!group.channels.length"
            :chips="badges(group)"
          >
            <template #actions>
              <v-btn
                size="small"
                variant="tonal"
                color="primary"
                prepend-icon="$edit"
                @click="editCommon(group)"
                >编辑</v-btn
              >
              <DeleteButton
                v-if="!group.channels.length"
                label="删除"
                confirm="删除未接入的模型和全部配置？"
                @remove="delete config.models[group.id]"
              />
            </template>

            <template #meta>
              <span>
                <v-icon icon="$layers" size="16" />
                {{
                  group.channels.map((c) => c.provider.name).join(" · ") ||
                  "暂未绑定供应商"
                }}
              </span>
              <span v-if="group.defaults.aliases?.length">
                别名：{{ group.defaults.aliases.join("、") }}
              </span>
            </template>
          </ManageCard>
        </div>
      </section>
    </template>
    <template v-else>
      <DetailHeader
        :title="current.defaults.display_name || current.id"
        @back="common = ''"
      >
        <template #actions>
          <DeleteButton
            v-if="!current.channels.length"
            label="删除模型"
            confirm="删除未接入的模型和全部配置？"
            @remove="
              delete config.models[current.id];
              common = '';
            "
          />
        </template>
      </DetailHeader>
      <div class="d-flex align-center flex-wrap ga-2">
        <v-tabs v-model="page" color="primary"
          ><v-tab value="basic">基础配置</v-tab
          ><v-tab value="abilities">模型能力</v-tab
          ><v-tab value="providers">供应商</v-tab></v-tabs
        >
        <v-spacer />
        <RefMenu :items="links(current)" @jump="emit('jump', $event)" />
      </div>
      <section v-if="page !== 'providers'" class="stat-card panel-card">
        <div class="model-heading mb-4">
          <h3 class="section-title">
            {{ page === "basic" ? "基本信息" : "生成能力" }}
          </h3>
          <v-spacer />
          <v-btn variant="text" @click="undoCommon">撤销属性修改</v-btn>
        </div>
        <div v-if="page === 'basic'" class="d-flex align-center ga-2 mb-4">
          <strong>模型 ID</strong>{{ current.id
          }}<v-btn color="primary" variant="text" @click="startNaming(current)"
            >修改</v-btn
          >
        </div>
        <ParameterFields v-if="page==='abilities'" :specs="sharedOptions" :negative="comparison?.length>0 && comparison.every(c=>c.negative_prompt)" :model-value="current.defaults.values" @update:model-value="updateCommon({...current.defaults,values:$event})"/>
        <LogicalFields
          :key="current.id"
          :row="current.defaults"
          :page="page"
          :defaults="defaultsFor(current)"
          @update="updateCommon"
        />
      </section>
      <template v-else>
        <section class="stat-card panel-card">
          <div class="card-head">
            <div class="d-flex align-center ga-3 flex-wrap">
              <h3 class="section-title">供应商优先级</h3>
              <span
                v-if="current.channels.length > 1"
                class="text-caption text-medium-emphasis"
              >
                拖动左侧手柄或点击箭头调整顺序
              </span>
            </div>
            <v-btn
              variant="flat"
              rounded="lg"
              color="primary"
              prepend-icon="$plus"
              @click="binding = true"
              >添加供应商</v-btn
            >
          </div>
          <p v-if="!current.channels.length" class="empty-state">
            尚未接入供应商
          </p>
          <SortableList
            v-else
            :items="current.channels"
            item-key="key"
            @move="(from, to) => moveChannel(current, from, to - from)"
          >
            <template #default="{ item: c }">
              <div class="channel-name">
                <strong>{{ c.provider.name }}</strong>
                <div class="text-medium-emphasis text-caption">
                  {{ c.upstream }}
                </div>
              </div>
              <span
                class="provider-card__type mt-0"
                :class="{ 'provider-card__type--muted': !c.enabled }"
              >
                {{ c.enabled ? "已启用" : "已停用" }}
              </span>
            </template>
            <template #actions="{ item: c }">
              <v-btn
                size="small"
                variant="tonal"
                color="primary"
                @click="editChannel(c)"
                >配置</v-btn
              >
              <DeleteButton
                label="移除"
                :confirm="
                  '从模型移除 ' +
                  c.key +
                  '？' +
                  links(current)
                    .map((r) => r.label)
                    .join('、')
                "
                @remove="detach(c)"
              />
            </template>
          </SortableList>
        </section>
        <ChannelComparison
          v-if="current.channels.length && !selected && !catalogError"
          :channels="comparison"
        />
        <v-dialog v-model="binding" max-width="520"
          ><v-card class="ig-dialog-card"
            ><v-card-title>添加供应商</v-card-title
            ><v-card-text>
              <FormField
                kind="select"
                label="供应商"
                v-model="providerName"
                :items="config.providers.map((p) => p.name)"
                class="mb-4"
              />
              <FormField
                kind="combobox"
                label="实际请求模型 ID"
                v-model="upstream"
                :items="candidateIds"
                :error-messages="
                  bound ? '已接入，请从原模型的供应商配置中修改归属' : ''
                "
              /> </v-card-text
            ><v-card-actions
              ><v-btn @click="binding = false">取消</v-btn
              ><v-btn
                :disabled="!provider || !upstream?.trim() || bound"
                color="primary"
                @click="attach"
                >添加</v-btn
              ></v-card-actions
            ></v-card
          ></v-dialog
        >
      </template>
    </template>
    <v-dialog v-model="creating" max-width="480">
      <v-card class="ig-dialog-card">
        <v-card-title>{{
          renaming ? "修改逻辑模型 ID" : "添加模型"
        }}</v-card-title>
        <v-card-text v-if="renaming">
          <p>{{ renaming.id }} · {{ renaming.channels.length }} 个模型关联</p>
          <p>保存时同步更新逻辑模型引用，已指定供应商的配置保留原绑定。</p>
          <div v-for="(r, i) in links(renaming)" :key="i">{{ r.label }}</div>
        </v-card-text>
        <v-card-text
          ><FormField
            kind="text-field"
            v-model.trim="newId"
            label="逻辑模型 ID"
            :error-messages="
              duplicate && newId !== renaming?.id ? '已存在同名模型' : ''
            "
            @keydown.enter="create"
        /></v-card-text>
        <v-card-actions
          ><v-spacer /><v-btn @click="creating = false">取消</v-btn
          ><v-btn
            color="primary"
            :disabled="!newId || duplicate"
            @click="create"
            >{{ renaming ? "应用到草稿" : "添加" }}</v-btn
          ></v-card-actions
        >
      </v-card>
    </v-dialog>
    <v-dialog
      :model-value="!!selected"
      max-width="860"
      scrollable
      @update:model-value="undoChannel"
    >
      <v-card v-if="selected" class="ig-dialog-card">
        <v-card-title class="d-flex align-center"
          ><span class="text-truncate">{{ selected.provider.name }}</span
          ><v-spacer /><v-switch
            class="flex-grow-0"
            color="primary"
            inset
            hide-details
            label="启用"
            :model-value="
              selected.provider.model_profiles?.[selected.upstream]?.enabled ??
              selected.enabled
            "
            @update:model-value="toggleLink"
        /></v-card-title>
        <v-card-text>
          <div class="d-flex align-center justify-end mb-2">
            <RefMenu
              :items="channelLinks"
              @jump="
                finishChannel();
                if (!selected) emit('jump', $event);
              "
            />
          </div><FormField
            kind="combobox"
            class="mb-4"
            label="实际请求模型 ID"
            v-model="requestId"
            :items="(selected.provider.model_cache || []).map((m) => m.id)"
            :error-messages="requestError" />
          <ModelProfile
            :form="selected.provider"
            :id="selected.upstream"
            :groups="groups"
            :defaults="selectedDefaults"
        /></v-card-text>
        <v-card-actions
          ><v-btn @click="undoChannel">撤销本次编辑</v-btn><v-spacer /><v-btn
            color="primary"
            :disabled="!!requestError"
            @click="finishChannel"
            >完成</v-btn
          ></v-card-actions
        >
      </v-card>
    </v-dialog>
  </div>
</template>
<script setup>
import ParameterFields from "../schema/ParameterFields.vue";
import { providerSettings } from "../../composables/providers.mjs";
import { apiPost } from "../../api";
import RefMenu from "./RefMenu.vue";
import { computed, ref, watch } from "vue";
import {
  modelGroups,
  moveChannel,
  references,
} from "../../composables/modelCatalog.mjs";
import { deepClone } from "../../constants/options.mjs";
import ManageCard from "../common/ManageCard.vue";
import DetailHeader from "../common/DetailHeader.vue";
import SortableList from "../common/SortableList.vue";
import ModelProfile from "./ModelProfile.vue";
import LogicalFields from "./LogicalFields.vue";
import ChannelComparison from "./ChannelComparison.vue";
import DeleteButton from "../common/DeleteButton.vue";
const props = defineProps({
  config: Object,
  sessions: Array,
  initialProvider: String,
  active: Boolean,
});
const emit = defineEmits(["jump", "providers", "rename"]);

const query = ref(""),
  filter = ref(props.initialProvider || null),
  page = ref("basic");
watch(
  () => props.initialProvider,
  (name) => {
    if (name) {
      common.value = "";
      filter.value = name;
      query.value = "";
    }
  },
);
const selected = ref(null),
  common = ref(""),
  creating = ref(false),
  newId = ref("");
const groups = computed(() => modelGroups(props.config));
const current = computed(() => groups.value.find((g) => g.id === common.value));
const binding = ref(false),
  providerName = ref(""),
  upstream = ref("");
const provider = computed(() =>
  props.config.providers.find((p) => p.name === providerName.value),
);
const candidateIds = computed(() =>
  (provider.value?.model_cache || []).map((m) => m.id),
);
const bound = computed(() =>
  provider.value?.available_models?.includes(upstream.value?.trim()),
);
watch(binding, (open) => {
  if (open) {
    providerName.value = "";
    upstream.value = common.value;
  }
});
function attach() {
  const p = provider.value,
    id = upstream.value.trim();
  if (!p || !id || bound.value) return;
  p.available_models = [...(p.available_models || []), id];
  p.model_profiles = {
    ...p.model_profiles,
    [id]: { ...p.model_profiles?.[id], logical_id: common.value },
  };
  binding.value = false;
}
function detach(c) {
  updateCommon(current.value.defaults);
  c.provider.available_models = c.provider.available_models.filter(
    (id) => id !== c.upstream,
  );
  if (c.provider.model_profiles) delete c.provider.model_profiles[c.upstream];
}
const catalog = ref({});
const catalogError = ref("");
watch(
  () => props.active && [props.config.providers, props.config.models],
  (draft, _, onCleanup) => {
    if (!draft) return;
    const [rows, models] = draft;
    if (!rows.length) {
      catalog.value = {};
      catalogError.value = "";
      return;
    }
    let stale = false;
    const timer = setTimeout(async () => {
      try {
        // Capability resolution needs no credentials, endpoints or request bodies.
        const providers = rows.map(row=>{
          const provider = providerSettings(row);
          delete provider.config.api_keys;
          return provider;
        });
        const data = await apiPost("page/models/catalog", { providers, models });
        if (stale) return;
        catalog.value = data.channels;
        catalogError.value = Object.values(data.channels).find((v) => v.error)?.error || "";
      } catch (error) {
        if (!stale) {
          catalog.value = {};
          catalogError.value = error.message;
        }
      }
    }, 180);
    onCleanup(() => {
      stale = true;
      clearTimeout(timer);
    });
  },
  { immediate: true, deep: true },
);
const comparison = computed(() => {
  const channels = current.value?.channels || [];
  if (!channels.every((c) => catalog.value[c.key]?.effective)) return null;
  return channels.map((c) => ({ model: c.key, ...catalog.value[c.key].effective }));
});
const sharedOptions=computed(()=>{
 const rows=comparison.value||[];
 return Object.fromEntries(Object.entries(rows[0]?.parameter_schema||{}).filter(([key])=>rows.every(c=>Object.hasOwn(c.parameter_schema,key))));
});
function defaultsFor(group) {
  const first = group.channels.find((c) => c.enabled) || group.channels[0];
  return catalog.value[first?.key]?.provider || {};
}
function badges(g) {
  const rows = g.channels
    .filter((c) => c.enabled)
    .map((c) => catalog.value[c.key]?.effective).filter(Boolean);
  return [
    ["text_to_image", "文生图"],

    ["negative_prompt","负面提示词"],["gif", "GIF"],
    ["references", "图生图"],
  ]
    .filter(([k]) => rows.some((r) => r[k] && r[k] !== "none"))
    .map(([, v]) => v);
}
const refs = computed(() => references(props.config, props.sessions));
function links(g) {
  const idFold = g.id.toLowerCase();
  const keys = new Set(g.channels.map((c) => c.key.toLowerCase()));
  return refs.value.filter(
    (r) =>
      r.value.toLowerCase() === idFold || keys.has(r.value.toLowerCase()),
  );
}
const filtered = computed(() =>
  groups.value.filter(
    (g) =>
      (!filter.value ||
        g.channels.some((c) => c.provider.name === filter.value)) &&
      [
        g.id,
        g.defaults.display_name,
        ...(g.defaults.aliases || []),
        ...g.channels.map((c) => c.key),
      ]
        .join(" ")
        .toLowerCase()
        .includes(query.value?.trim().toLowerCase() || ""),
  ),
);
const renaming = ref(null);
const previous = ref(null);
const clone = deepClone;
const channelLinks = computed(() => {
  const group = groups.value.find((g) =>
    g.channels.some((c) => c.key === selected.value?.key),
  );
  return group
    ? links(group).filter(
        (r) =>
          r.value === selected.value.key ||
          r.value.toLowerCase() === group.id.toLowerCase(),
      )
    : [];
});
function startNaming(group = null) {
  renaming.value = group;
  newId.value = group?.id || "";
  creating.value = true;
}
defineExpose({
  list() {
    common.value = "";
    filter.value = null;
    query.value = "";
  },
});
function editCommon(group) {
  page.value = "basic";
  previous.value = Object.hasOwn(props.config.models, group.id)
    ? clone(group.defaults)
    : null;
  common.value = group.id;
}
function undoCommon() {
  if (previous.value === null) delete props.config.models[common.value];
  else updateCommon(previous.value);
  common.value = "";
}
watch(
  () => props.config,
  () => {
    if (current.value) editCommon(current.value);
  },
);
const channelBefore = ref(null);
const requestId = ref("");
const requestError = computed(() => {
  const id = requestId.value?.trim(),
    c = selected.value;
  if (!c || id === c.upstream) return "";
  if (!id) return "请填写模型 ID";
  if (c.provider.available_models.includes(id)) return "已接入此 ID";
  if (channelLinks.value.some((r) => r.value === c.key))
    return "请先解除对原供应商模型的直接引用";
  return "";
});
const selectedDefaults = computed(() => {
  const layers = catalog.value[selected.value?.key];
  const inherited = layers?.inherited || current.value?.defaults || {};
  return layers?.effective?.dynamic_parameters
    ? { ...inherited, parameter_schema: layers.effective.parameter_schema }
    : inherited;
});
function toggleLink(enabled){
 const {provider,upstream}=selected.value
 provider.model_profiles={...provider.model_profiles,[upstream]:{...provider.model_profiles?.[upstream],enabled}}
}
function finishChannel() {
  const c = selected.value,
    id = requestId.value.trim();
  if (requestError.value) return;
  if (id !== c.upstream) {
    const p = c.provider;
    const profiles = { ...p.model_profiles };
    const next = {
      ...profiles[c.upstream],
      logical_id: profiles[c.upstream]?.logical_id || common.value,
    };
    delete profiles[c.upstream];
    p.model_profiles = { ...profiles, [id]: next };
    p.available_models = p.available_models.map((m) =>
      m === c.upstream ? id : m,
    );
  }
  selected.value = null;
}
function editChannel(c) {
  requestId.value = c.upstream;
  channelBefore.value = c.provider.model_profiles
    ? clone(c.provider.model_profiles)
    : null;
  selected.value = c;
}
function undoChannel() {
  if (channelBefore.value === null)
    delete selected.value.provider.model_profiles;
  else selected.value.provider.model_profiles = channelBefore.value;
  selected.value = null;
}
const duplicate = computed(() => {
  const id = newId.value.trim().toLowerCase();
  const selfFold = renaming.value?.id?.toLowerCase() || "";
  if (
    ["自动", "auto", "__proto__", "constructor", "prototype"].includes(id) ||
    id.startsWith("@route/")
  ) {
    return true;
  }
  return groups.value.some(
    (g) =>
      (g.id.toLowerCase() === id && g.id.toLowerCase() !== selfFold) ||
      g.channels.some((c) => c.key.toLowerCase() === id),
  );
});
function updateCommon(row) {
  props.config.models = { ...props.config.models, [common.value]: row };
}
function create() {
  if (!newId.value || duplicate.value) return;
  if (renaming.value) {
    const group = renaming.value;
    for (const { provider, upstream, row } of group.channels) {
      provider.model_profiles = {
        ...provider.model_profiles,
        [upstream]: { ...row, logical_id: newId.value },
      };
    }
    delete props.config.models[group.id];
    props.config.models = {
      ...props.config.models,
      [newId.value]: group.defaults,
    };
    emit("rename", group.id, newId.value);
    renaming.value = null;
  } else props.config.models = { ...props.config.models, [newId.value]: {} };
  editCommon(groups.value.find((g) => g.id === newId.value));

  creating.value = false;
  newId.value = "";
  filter.value = null;
  query.value = "";
}
</script>
<style scoped>
.model-heading {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  overflow-wrap: anywhere;
  line-height: 1.5;
}
.channel-name {
  flex: 1;
  min-width: 140px;
}
</style>
