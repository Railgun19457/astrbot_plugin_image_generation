<template>
  <div class="cfg-stack">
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
            :items="config.api_providers.map((p) => p.name)"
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
          <div
            v-for="group in filtered"
            :key="group.id"
            class="provider-card"
          >
            <div class="provider-card__head">
              <div class="provider-card__title-wrap">
                <div
                  class="provider-card__name text-truncate"
                  :title="group.defaults.display_name || group.id"
                >
                  {{ group.defaults.display_name || group.id }}
                </div>
                <span
                  class="provider-card__type"
                  :class="{ 'provider-card__type--muted': !group.channels.length }"
                >
                  {{
                    group.channels.length
                      ? `${group.channels.filter((c) => c.enabled).length} / ${group.channels.length} 个接入已启用`
                      : "未接入供应商"
                  }}
                </span>
              </div>
              <div class="provider-card__actions">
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
              </div>
            </div>

            <div class="provider-card__meta">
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
            </div>

            <div v-if="badges(group).length" class="provider-card__models">
              <span
                v-for="label in badges(group)"
                :key="label"
                class="model-chip"
              >
                {{ label }}
              </span>
            </div>
          </div>
        </div>
      </section>
    </template>
    <template v-else>
      <section class="panel-card stat-card">
        <div class="model-heading">
          <v-btn
            variant="tonal"
            rounded="lg"
            prepend-icon="$arrowLeft"
            @click="common = ''"
            >返回列表</v-btn
          >
          <h2 class="section-title">
            {{ current.defaults.display_name || current.id }}
          </h2>
          <v-spacer />
          <DeleteButton
            v-if="!current.channels.length"
            label="删除模型"
            confirm="删除未接入的模型和全部配置？"
            @remove="
              delete config.models[current.id];
              common = '';
            "
          />
        </div>
      </section>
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
          <TransitionGroup
            v-else
            name="channel-list"
            tag="div"
            class="channel-list"
          >
            <div
              v-for="(c, i) in current.channels"
              :key="c.key"
              class="channel-row"
              :class="{ 'channel-row--dragging': dragKey === c.key }"
              draggable="true"
              @dragstart="onDragStart(c, i, $event)"
              @dragenter.prevent="onDragEnter(i)"
              @dragover.prevent
              @dragend="onDragEnd"
            >
              <span
                class="drag-handle"
                title="拖动排序"
                aria-label="拖动排序"
              >
                <svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor">
                  <circle cx="5.5" cy="3.5" r="1.3" />
                  <circle cx="10.5" cy="3.5" r="1.3" />
                  <circle cx="5.5" cy="8" r="1.3" />
                  <circle cx="10.5" cy="8" r="1.3" />
                  <circle cx="5.5" cy="12.5" r="1.3" />
                  <circle cx="10.5" cy="12.5" r="1.3" />
                </svg>
              </span>
              <span class="channel-rank">{{ i + 1 }}</span>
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
              <div class="channel-ops">
                <v-btn
                  icon="$arrowUp"
                  size="small"
                  variant="text"
                  aria-label="上移"
                  :disabled="!i"
                  @click="moveChannel(current, i, -1)"
                />
                <v-btn
                  icon="$arrowDown"
                  size="small"
                  variant="text"
                  aria-label="下移"
                  :disabled="i === current.channels.length - 1"
                  @click="moveChannel(current, i, 1)"
                />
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
              </div>
            </div>
          </TransitionGroup>
        </section>
        <ChannelComparison
          :key="current.channels.map((c) => c.priority).join()"
          v-if="current.channels.length && !selected"
          :model="current.id"
          :providers="config.api_providers"
          :models="config.models"
        />
        <v-dialog v-model="binding" max-width="520"
          ><v-card class="ig-dialog-card"
            ><v-card-title>添加供应商</v-card-title
            ><v-card-text>
              <FormField
                kind="select"
                label="供应商"
                v-model="providerName"
                :items="config.api_providers.map((p) => p.name)"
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
import RefMenu from "./RefMenu.vue";
import { computed, ref, watch } from "vue";
import {
  modelGroups,
  moveChannel,
  references,
} from "../../composables/modelCatalog.mjs";
import ModelProfile from "./ModelProfile.vue";
import LogicalFields from "./LogicalFields.vue";
import ChannelComparison from "./ChannelComparison.vue";
import DeleteButton from "../common/DeleteButton.vue";
const props = defineProps({
  config: Object,
  sessions: Array,
  initialProvider: String,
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
const drag = ref(-1),
  dragKey = ref(""),
  binding = ref(false),
  providerName = ref(""),
  upstream = ref("");
function onDragStart(c, index, event) {
  drag.value = index;
  dragKey.value = c.key;
  if (event?.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", c.key);
  }
}
function onDragEnter(targetIndex) {
  if (drag.value < 0 || drag.value === targetIndex) return;
  moveChannel(current.value, drag.value, targetIndex - drag.value);
  drag.value = targetIndex;
}
function onDragEnd() {
  drag.value = -1;
  dragKey.value = "";
}
const provider = computed(() =>
  props.config.api_providers.find((p) => p.name === providerName.value),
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
function defaultsFor(
  group,
  c = group.channels.find((c) => c.enabled) || group.channels[0],
) {
  const p = c?.provider || {},
    caps = p.capability_options || [];
  const refs = caps.includes("图生图") || caps.includes("image_to_image");
  return {
    text_to_image: caps.includes("文生图") || caps.includes("text_to_image"),
    references: refs ? "optional" : "none",
    edit:
      (group.defaults.references ?? (refs ? "optional" : "none")) !== "none",
    gif:
      p.__template_key === "openai" &&
      (p.auto_gif === true || p.output_format === "gif"),
    supports_ratio:caps.includes("宽高比")||caps.includes("aspect_ratio"),
    supports_resolution:caps.includes("分辨率")||caps.includes("resolution"),
    supports_pixels:["openai","custom_http"].includes(p.__template_key),
    size_policy: "nearest",
    ...p.model_cache?.find((m) => m.id === c?.upstream)?.capabilities,
  };
}
function badges(g) {
  const rows = g.channels
    .filter((c) => c.enabled)
    .map((c) => ({ ...defaultsFor(g, c), ...g.defaults, ...c.row }));
  return [
    ["text_to_image", "文生图"],

    ["gif", "GIF"],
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
const clone = (value) => JSON.parse(JSON.stringify(value));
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
const selectedDefaults = ref({});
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
  selectedDefaults.value = {
    ...defaultsFor(current.value, c),
    ...current.value.defaults,
  };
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




.model-heading,
.channel-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  overflow-wrap: anywhere;
}
.model-heading {
  line-height: 1.5;
  padding-right: 12px;
}
.model-actions {
  gap: 6px;
  margin-bottom: 12px;
}
.channel-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.channel-row {
  padding: 12px 14px;
  border: 1px solid var(--stats-border);
  border-radius: 12px;
  background: var(--stats-surface);
  font-size: 14px;
  cursor: grab;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease,
    background-color 0.16s ease,
    opacity 0.16s ease;
}
.channel-row:hover {
  border-color: var(--stats-border-strong);
}
.channel-row--dragging {
  cursor: grabbing;
  opacity: 0.6;
  border-color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.08);
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.1);
}
.drag-handle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--stats-muted);
  padding: 4px 2px;
  flex-shrink: 0;
  cursor: grab;
}
.channel-row:hover .drag-handle {
  color: rgb(var(--v-theme-primary));
}
.channel-rank {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
  flex-shrink: 0;
}
.channel-name {
  flex: 1;
  min-width: 140px;
}
.channel-ops {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.channel-list-move {
  transition: transform 0.24s cubic-bezier(0.2, 0.8, 0.2, 1);
}
</style>
