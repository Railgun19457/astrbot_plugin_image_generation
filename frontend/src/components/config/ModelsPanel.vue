<template>
  <div class="cfg-stack">
    <section class="stat-card panel-card">
      <div class="card-head">
        <h2 class="section-title">模型管理</h2>
        <v-btn
          color="primary"
          variant="tonal"
          prepend-icon="$plus"
          @click="startNaming()"
          >新增逻辑模型</v-btn
        >
      </div>
      <div class="cfg-grid">
        <FormField kind="text-field"
          v-model="query"
          label="搜索模型、别名或渠道"
          clearable
          hide-details
        />
        <FormField kind="select"
          v-model="filter"
          label="供应商"
          :items="config.api_providers.map((p) => p.name)"
          clearable
          hide-details
        />
      </div>
    </section>
    <div v-if="!filtered.length" class="stat-card panel-card empty-state">
      {{ groups.length ? "没有匹配的模型" : "尚未接入模型" }}
      <v-btn variant="text" color="primary" @click="emit('providers')"
        >管理供应商</v-btn
      >
    </div>
    <v-expansion-panels v-model="expanded" multiple>
      <v-expansion-panel
        v-for="group in filtered"
        :key="group.id"
        :value="group.id"
        class="stat-card"
      >
        <v-expansion-panel-title>
          <div class="model-heading">
            <strong>{{ group.defaults.display_name || group.id }}</strong>
            <span
              v-if="group.defaults.display_name"
              class="text-medium-emphasis"
              >{{ group.id }}</span
            >
            <v-chip
              size="small"
              :color="
                group.channels.some((c) => c.enabled) ? 'primary' : 'warning'
              "
            >
              {{
                group.channels.length
                  ? group.channels.filter((c) => c.enabled).length +
                    " / " +
                    group.channels.length +
                    " 渠道启用"
                  : "未绑定渠道"
              }}
            </v-chip>
          </div>
        </v-expansion-panel-title>
        <v-expansion-panel-text>
          <div class="model-actions">
            <v-btn variant="tonal" color="primary" @click="editCommon(group)"
              >编辑公共属性</v-btn
            >
            <v-btn variant="text" @click="startNaming(group)">修改 ID</v-btn>
            <v-btn
              v-if="group.channels.length"
              variant="text"
              @click="compare = group.id"
              >查看有效能力</v-btn
            >
            <v-btn
              v-if="group.channels.length"
              variant="text"
              @click="addShortcut({ model: group.id })"
              >创建快捷指令</v-btn
            >
            <DeleteButton
              v-if="!group.channels.length"
              label="删除未绑定模型"
              confirm="删除该模型的公共设置？"
              @remove="delete config.models[group.id]"
            />
          </div>
          <p v-if="group.defaults.description" class="mb-3">
            {{ group.defaults.description }}
          </p>
          <div
            v-for="(c, i) in group.channels"
            :key="c.key"
            class="channel-row"
          >
            <div class="channel-name">
              <strong>{{ c.provider.name }}</strong>
              <div class="text-medium-emphasis">{{ c.upstream }}</div>
            </div>
            <span>{{ c.enabled ? "优先级 " + c.priority : "已停用" }}</span>
            <div>
              <v-btn
                icon="$arrowUp"
                size="small"
                variant="text"
                aria-label="上移渠道"
                :disabled="!i"
                @click="moveChannel(group, i, -1)"
              />
              <v-btn
                icon="$arrowDown"
                size="small"
                variant="text"
                aria-label="下移渠道"
                :disabled="i === group.channels.length - 1"
                @click="moveChannel(group, i, 1)"
              />
              <v-btn variant="text" color="primary" @click="editChannel(c)"
                >编辑渠道</v-btn
              >
            </div>
          </div>
          <div v-if="links(group).length" class="model-actions mt-3">
            <span>使用位置</span>
            <v-chip
              v-for="(r, i) in links(group)"
              :key="i"
              @click="emit('jump', r.page)"
              >{{ r.label }}</v-chip
            >
          </div>
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
    <v-dialog v-model="creating" max-width="480">
      <v-card class="ig-dialog-card">
        <v-card-title>{{
          renaming ? "修改逻辑模型 ID" : "新增逻辑模型"
        }}</v-card-title>
        <v-card-text v-if="renaming">
          <p>{{ renaming.id }} · {{ renaming.channels.length }} 个渠道</p>
          <p>保存时同步更新逻辑模型引用，指定渠道保持原绑定。</p>
          <div v-for="(r, i) in links(renaming)" :key="i">{{ r.label }}</div>
        </v-card-text>
        <v-card-text
          ><FormField kind="text-field"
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
      :model-value="!!current"
      max-width="800"
      scrollable
      @update:model-value="common = ''"
    >
      <v-card v-if="current" class="ig-dialog-card">
        <v-card-title>公共属性 · {{ current.id }}</v-card-title>
        <v-card-text>
          <p class="mb-4 text-medium-emphasis">
            {{
              current.channels.map((c) => c.key).join("、") || "尚未绑定渠道"
            }}
          </p>
          <v-alert
            v-if="overrides.length"
            class="mb-4"
            type="info"
            variant="tonal"
            >以下渠道保留独立覆盖值：{{ overrides.join("、") }}</v-alert
          >
          <LogicalFields :row="current.defaults" @update="updateCommon" />
        </v-card-text>
        <v-card-actions class="flex-wrap"
          ><v-btn @click="undoCommon">撤销本次编辑</v-btn
          ><v-btn @click="updateCommon({})">清除公共设置</v-btn
          ><v-spacer /><v-btn color="primary" @click="common = ''"
            >返回列表</v-btn
          ></v-card-actions
        >
      </v-card>
    </v-dialog>
    <v-dialog
      :model-value="!!selected"
      max-width="860"
      scrollable
      @update:model-value="selected = null"
    >
      <v-card v-if="selected" class="ig-dialog-card">
        <v-card-title>渠道 · {{ selected.key }}</v-card-title>
        <v-card-text>
          <v-alert
            v-if="channelLinks.length"
            class="mb-4"
            type="info"
            variant="tonal"
          >
            修改归属或停用前，请核对关联配置
            <v-chip
              v-for="(r, i) in channelLinks"
              class="ma-1"
              :key="i"
              @click="
                selected = null;
                emit('jump', r.page);
              "
              >{{ r.label }}</v-chip
            >
          </v-alert>
          <ModelProfile
            :form="selected.provider"
            :id="selected.upstream"
            :groups="groups"
        /></v-card-text>
        <v-card-actions
          ><v-btn @click="undoChannel">撤销本次编辑</v-btn><v-spacer /><v-btn
            color="primary"
            @click="selected = null"
            >返回列表</v-btn
          ></v-card-actions
        >
      </v-card>
    </v-dialog>
    <ChannelComparison
      v-if="compare"
      :model="compare"
      :providers="config.api_providers"
      :models="config.models"
      @close="compare = ''"
    />
  </div>
</template>
<script setup>
import { computed, ref, inject, watch } from "vue";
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
const addShortcut = inject("addShortcut");
const query = ref(""),
  filter = ref(props.initialProvider || null),
  expanded = ref([]);
watch(
  () => props.initialProvider,
  (name) => {
    if (name) {
      filter.value = name;
      query.value = "";
    }
  },
);
const selected = ref(null),
  common = ref(""),
  compare = ref(""),
  creating = ref(false),
  newId = ref("");
const groups = computed(() => modelGroups(props.config));
const current = computed(() => groups.value.find((g) => g.id === common.value));
const overrides = computed(
  () =>
    current.value?.channels
      .filter((c) =>
        Object.keys(c.row).some(
          (k) =>
            ![
              "logical_id",
              "enabled",
              "parameters",
              "priority",
              "size_policy",
              "default_size",
            ].includes(k),
        ),
      )
      .map((c) => c.key) || [],
);
const refs = computed(() => references(props.config, props.sessions));
function links(g) {
  return refs.value.filter(
    (r) =>
      r.value.toLowerCase() === g.id.toLowerCase() ||
      g.channels.some((c) => c.key === r.value),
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
function editCommon(group) {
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
function editChannel(c) {
  previous.value = c.provider.model_profiles
    ? clone(c.provider.model_profiles)
    : null;
  selected.value = c;
}
function undoChannel() {
  if (previous.value === null) delete selected.value.provider.model_profiles;
  else selected.value.provider.model_profiles = previous.value;
  selected.value = null;
}
const duplicate = computed(() => {
  const id = newId.value.toLowerCase();
  return (
    ["自动", "auto", "__proto__", "constructor", "prototype"].includes(id) ||
    groups.value.some(
      (g) =>
        g.id.toLowerCase() === id ||
        g.channels.some((c) => c.key.toLowerCase() === id),
    )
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
  expanded.value = [common.value];
  creating.value = false;
  newId.value = "";
  filter.value = null;
  query.value = "";
}
</script>
<style scoped>
.model-heading,
.model-actions,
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
.channel-row {
  padding: 12px 0;
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.1);
  font-size: 14px;
}
.channel-name {
  flex: 1;
  min-width: 120px;
}
</style>
