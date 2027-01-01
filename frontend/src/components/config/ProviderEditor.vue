<template>
  <DetailHeader
    :title="
      editor.index >= 0 ? editor.form.name || '编辑供应商' : '添加新供应商'
    "
    :badge="template.name"
    @back="dirty ? saveEditor() : emit('close')"
  >
    <template #actions>
      <v-switch
        v-model="editor.form.enabled"
        color="primary"
        inset
        density="compact"
        hide-details
        label="启用供应商"
        class="flex-grow-0"
      />
      <v-btn variant="text" @click="emit('close')">{{
        editor.index < 0 ? "取消添加" : "撤销本次编辑"
      }}</v-btn>
    </template>
  </DetailHeader>

  <div class="d-flex align-center flex-wrap ga-2">
    <v-tabs v-model="page" color="primary"
      ><v-tab value="basic">基础配置</v-tab
      ><v-tab value="advanced">高级配置</v-tab>
      <v-tab v-if="editor.form.type === 'novelai'" value="nai-artists"
        >NAI 画师库</v-tab
      ></v-tabs
    ><v-spacer /><RefMenu
      v-if="providers[editor.index]"
      :items="references"
      @jump="emit('jump', $event)"
    />
  </div>
  <div v-show="page === 'basic'" class="cfg-stack">
    <!-- Section 1: Connection -->
    <section class="stat-card panel-card">
      <div class="card-head compact">
        <div>
          <h3 class="section-title">基础连接</h3>
        </div>
        <v-btn
          variant="text"
          color="primary"
          :disabled="
            remote.loading || (template?.oauth && !canFetchCodexModels)
          "
          @click="fetchRemoteModels(true)"
          >测试列表连接</v-btn
        >
      </div>

      <div class="editor-grid">
        <SchemaField
          v-for="key in basicFields"
          :key="key"
          :meta="fieldMeta(key)"
          :label="fieldLabel(key) + (fieldMeta(key).required ? ' *' : '')"
          v-model="fieldTarget(key)[key]"
          :error="jsonError(key)"
        />
      </div>
    </section>

    <ProviderKeys
      v-if="active && page === 'basic' && hasField('api_keys')"
      :key="editor.form.id"
      :provider-id="editor.form.id"
      :keys="editor.form.config.api_keys"
    />

    <ProviderOAuth
      v-if="template.oauth"
      :auth="codexAuth"
      :config="editor.form.config"
      :providers="providers"
      :loading="remote.loading"
      @reset="resetRemoteState"
    />
    <ProviderWorkflow
      v-if="hasField('workflow_file')"
      ref="workflow"
      :config="editor.form.config"
      :meta="fieldMeta('workflow_file')"
    />
    <ProviderModels
      v-if="hasField('available_models')"
      :form="editor.form"
      :missing="missing"
      :remote="remote"
      :disabled="template.oauth && !canFetchCodexModels"
      @fetch="fetchRemoteModels()"
    />
  </div>
  <div v-show="page === 'advanced'" class="cfg-stack">
    <SchemaForm
      :sections="fieldSections"
      :fields="currentTemplateItems"
      :target="fieldTarget"
      :error-for="jsonError"
    >
      <template #controller_model="{ field: key }">
        <ConfigField
          class="codex-controller-model"
          :label="fieldLabel(key)"
          :description="fieldHint(key)"
        >
          <FormField
            kind="combobox"
            v-model="editor.form.config[key]"
            :aria-label="fieldLabel(key)"
            :items="codexControllerModels"
            :placeholder="
              codexAuth.status?.default_controller_model || '自动选择'
            "
            variant="outlined"
            density="comfortable"
            clearable
            hide-details="auto"
          />
        </ConfigField>
      </template>
    </SchemaForm>
    <details
      v-if="Object.keys(template?.parameters || {}).length"
      class="stat-card panel-card"
    >
      <summary class="section-title">默认生成参数</summary>
      <ParameterFields
        v-model="editor.form.defaults"
        :specs="template.parameters"
      />
    </details>
    <ProviderAdvanced :form="editor.form.config" :policy="template.policy" />
  </div>
  <NAIArtistCatalogView
    v-if="editor.form.type === 'novelai' && catalogOpened"
    v-show="page === 'nai-artists'"
    ref="catalog"
    :refresh-key="refreshKey"
  />
</template>
<script setup>
import { provide, computed, inject, reactive, ref, watch } from "vue";
import { useProviderDiscovery } from "../../composables/useProviderDiscovery";
import DetailHeader from "../common/DetailHeader.vue";
import ParameterFields from "../schema/ParameterFields.vue";
import SchemaField from "../schema/SchemaField.vue";
import SchemaForm from "../schema/SchemaForm.vue";
import ConfigField from "./ConfigField.vue";
import ProviderAdvanced from "./ProviderAdvanced.vue";
import ProviderKeys from "./ProviderKeys.vue";
import ProviderModels from "./ProviderModels.vue";
import ProviderOAuth from "./ProviderOAuth.vue";
import ProviderWorkflow from "./ProviderWorkflow.vue";
import RefMenu from "./RefMenu.vue";
import NAIArtistCatalogView from "../../views/NAIArtistCatalogView.vue";

const props = defineProps({
  active: Boolean,
  refreshKey: { type: Number, default: 0 },
  editor: Object,
  template: Object,
  providers: Array,
  references: Array,
});
const emit = defineEmits(["close", "save", "jump"]);
const editor = props.editor;
const workflow = ref(null);
const invalidFields = reactive(new Set());
provide("invalidSchemaFields", invalidFields);
const notify = inject("notify", () => {});
const page = ref("basic");
const catalogOpened = ref(false);
const catalog = ref(null);
watch(page, (value) => {
  if (value === "nai-artists") catalogOpened.value = true;
});
function canCloseCatalog() {
  if (!catalog.value?.dirty && !catalog.value?.busy) return true;
  page.value = "nai-artists";
  notify("请等待画师库操作完成，或先保存/放弃画师库修改", "warning");
  return false;
}
const original = JSON.stringify(editor.form);
const dirty = computed(
  () =>
    invalidFields.size > 0 ||
    editor.index < 0 ||
    JSON.stringify(editor.form) !== original,
);
const remote = reactive({
  loading: false,
  fetched: false,
  error: "",

  models: [],
});

const codexAuth = reactive({
  busy: "",
  status: null,
  reusable: [],
  limits: null,
  authorizeUrl: "",
  callbackInput: "",
  error: "",
});

const canFetchCodexModels = computed(
  () => !codexAuth.busy && !!codexAuth.status?.authorized,
);
const codexControllerModels = computed(
  () => codexAuth.status?.discovered_models || [],
);

const currentTemplateItems = computed(() => props.template.items);
function fieldTarget(key) {
  const scope = fieldMeta(key).scope;
  if (scope === "provider") return editor.form;
  return scope === "defaults" ? editor.form.defaults : editor.form.config;
}
const visibleFields = computed(() =>
  Object.keys(currentTemplateItems.value).filter((key) => {
    const meta = fieldMeta(key);
    return (
      meta.placement !== "special" &&
      (!meta.requires_policy || props.template.policy[meta.requires_policy]) &&
      Object.entries(meta.condition || {}).every(
        ([name, expected]) => fieldTarget(name)[name] === expected,
      )
    );
  }),
);
const basicFields = computed(() =>
  visibleFields.value.filter((key) => fieldMeta(key).placement === "basic"),
);
const fieldSections = computed(() => {
  const remaining = new Set(
    visibleFields.value.filter((key) => !basicFields.value.includes(key)),
  );
  const sections = [
    {
      id: "network",
      title: "网络连接",
      fields: [...remaining].filter(
        (key) => fieldMeta(key).placement === "network",
      ),
    },
    ...(props.template.sections || []),
  ];
  const result = sections.map(({ id, title, fields, collapsed }) => ({
    collapsed,
    id,
    title,
    fields: fields.filter((key) => remaining.delete(key)),
  }));
  if (remaining.size) {
    result.push({ id: null, title: "协议专属参数", fields: [...remaining] });
  }
  return result.filter((section) => section.fields.length);
});
function hasField(key) {
  return key in currentTemplateItems.value;
}

function fieldMeta(key) {
  return currentTemplateItems.value?.[key] || {};
}

function fieldLabel(key, fallback = "") {
  return fieldMeta(key).description || fallback || key;
}

function fieldHint(key) {
  return fieldMeta(key).hint || "";
}

function jsonError(key) {
  const meta = fieldMeta(key);
  if (meta.editor_language !== "json") {
    return "";
  }
  const raw = String(fieldTarget(key)[key] || "").trim();
  if (!raw) {
    return "";
  }
  try {
    JSON.parse(raw);
    return "";
  } catch (err) {
    return `JSON 格式错误: ${err.message}`;
  }
}

const canSaveEditor = computed(() => {
  if (codexAuth.busy || remote.loading || workflow.value?.busy) return false;
  if (!String(editor.form.name || "").trim()) {
    return false;
  }
  for (const key of visibleFields.value) {
    if (
      (fieldMeta(key).required &&
        !String(fieldTarget(key)[key] ?? "").trim()) ||
      jsonError(key)
    ) {
      return false;
    }
  }
  return true;
});

const { missing, resetRemoteState, fetchRemoteModels } = useProviderDiscovery(
  editor,
  remote,
  codexAuth,
  notify,
);

const cached = editor.form.config.model_cache;
if (cached?.length) {
  remote.models = cached;
  remote.fetched = true;
}
function saveEditor() {
  if (!canCloseCatalog()) return false;
  if (!canSaveEditor.value || invalidFields.size) {
    notify("请检查供应商名称、必填项和 JSON 格式，或等待加载结束", "error");
    return false;
  }
  const cleaned = JSON.parse(JSON.stringify(editor.form));
  cleaned.name = cleaned.name.trim();
  if (
    props.providers.some(
      (p, i) =>
        i !== editor.index &&
        p.name.toLowerCase() === cleaned.name.toLowerCase(),
    )
  ) {
    notify("供应商名称重复", "error");
    return false;
  }
  const config = cleaned.config;
  for (const key of ["timeout", "max_retry_attempts"]) {
    if (config[key] === "") delete config[key];
  }
  if (config.api_keys)
    config.api_keys = config.api_keys.map((k) => k.trim()).filter(Boolean);
  for (const [key, meta] of Object.entries(currentTemplateItems.value)) {
    if (
      meta.type === "list" &&
      meta.items_type === "int" &&
      Array.isArray(config[key])
    )
      config[key] = config[key].map(Number);
  }
  for (const key of [
    "min_interval_ms",
    "max_requests",
    "max_inflight",
    "task_timeout",
    "retry_backoff_ms",
  ]) {
    if (!config[key]) delete config[key];
  }
  emit("save", cleaned);
  return true;
}
defineExpose({ dirty, saveEditor, canCloseCatalog });
</script>
<style scoped>
.editor-stack {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

summary {
  cursor: pointer;
}
.editor-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  gap: 20px;
}

.editor-grid--two {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
}
</style>
