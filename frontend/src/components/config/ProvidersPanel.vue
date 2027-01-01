<template>
  <div class="cfg-stack">
    <!-- Provider List View -->
    <section v-if="!editor" class="stat-card panel-card">
      <div class="card-head">
        <div>
          <h2 class="section-title">
            {{ t("config.providers.title", "图像模型供应商") }}
          </h2>
        </div>

        <v-btn
          color="primary"
          variant="flat"
          rounded="lg"
          prepend-icon="$plus"
          @click="pickerOpen = true"
        >
          {{ t("config.providers.add", "添加供应商") }}
        </v-btn>
      </div>

      <FormField
        kind="text-field"
        v-if="providers.length"
        v-model="query"
        label="搜索供应商、协议或模型"
        clearable
        hide-details
        class="mb-4"
      />
      <div v-if="!providers.length" class="empty-state centered">
        {{
          t(
            "config.providers.empty",
            "尚未配置任何图像供应商，点击右上角“添加供应商”开始配置。",
          )
        }}
      </div>

      <div v-else-if="!filtered.length" class="empty-state centered">
        没有匹配的供应商
      </div>
      <div v-else class="provider-grid">
        <ManageCard
          v-for="{ item, index } in filtered"
          :key="item.id"
          :title="item.name || t('config.providers.unnamed', '未命名供应商')"
          :badge="templateTitle(item.type)"
          :chips="modelIds(item)"
        >
          <template #actions>
            <v-btn
              size="small"
              variant="tonal"
              color="primary"
              prepend-icon="$edit"
              @click="openEdit(index)"
            >
              {{ t("config.common.edit", "编辑") }}
            </v-btn>
            <v-btn
              icon="$copy"
              size="small"
              variant="text"
              :title="t('config.providers.duplicate', '复制')"
              :loading="duplicatingProvider === item"
              :disabled="!!duplicatingProvider && duplicatingProvider !== item"
              @click="duplicateProvider(index)"
            />
            <DeleteButton
              label="删除"
              :confirm="removalText(item)"
              @remove="removeProvider(index)"
            />
          </template>

          <template #meta>
            <v-chip v-if="item.enabled === false" size="small">已停用</v-chip>
            <v-btn
              v-if="item.models.length"
              size="small"
              variant="tonal"
              color="primary"
              @click="emit('models', item.name)"
            >
              <v-icon icon="$layers" size="16" class="mr-1" />管理
              {{ modelIds(item).length }}
              {{ t("config.providers.modelsUnit", "个模型") }}
            </v-btn>
            <span v-else>暂未启用模型</span>
            <span v-if="templates[item.type]?.oauth">
              <v-icon icon="$shield" size="16" />
              OAuth 授权
            </span>
            <span v-else>
              <v-icon icon="$key" size="16" />
              {{ (item.config.api_keys || []).length }}
              {{ t("config.providers.keysUnit", "个密钥") }}
            </span>
          </template>

          <template #extra>
            <div
              v-if="item.config.base_url && !templates[item.type]?.oauth"
              class="provider-card__url"
              :title="item.config.base_url"
            >
              {{ item.config.base_url }}
            </div>
          </template>
        </ManageCard>
      </div>
    </section>

    <ProviderEditor
      v-else
      ref="editorView"
      :key="editor.form.id"
      :editor="editor"
      :template="templates[editor.form.type]"
      :providers="providers"
      :active="active"
      :refresh-key="refreshKey"
      :references="
        editor.index < 0 ? [] : providerRefs(providers[editor.index])
      "
      @jump="emit('jump', $event)"
      @close="closeEditor"
      @save="applyEditor"
    />
    <!-- Choose Provider Template Dialog -->
    <v-dialog v-model="pickerOpen" max-width="820" scrollable>
      <v-card class="ig-dialog-card">
        <div class="ig-dialog-head">
          <div>
            <h3 class="ig-dialog-title">
              {{ t("config.providers.pickTemplate", "选择供应商接口类型") }}
            </h3>
            <p class="ig-dialog-subtitle">
              根据目标平台或中转站支持的协议选择对应的适配器模板。
            </p>
          </div>
          <v-btn
            icon="$close"
            variant="text"
            size="small"
            @click="pickerOpen = false"
          />
        </div>

        <v-card-text class="ig-dialog-body">
          <div class="template-picker-grid">
            <button
              v-for="(tpl, key) in templates"
              :key="key"
              type="button"
              class="template-picker-item"
              @click="startCreate(key)"
            >
              <div class="template-picker-item__title">
                {{ tpl.name || key }}
              </div>
              <div class="template-picker-item__hint">{{ tpl.hint || "" }}</div>
            </button>
          </div>
        </v-card-text>

        <v-card-actions class="ig-dialog-actions">
          <v-spacer />
          <v-btn variant="text" @click="pickerOpen = false">
            {{ t("config.common.cancel", "取消") }}
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>
<script setup>
import { computed, ref, inject } from "vue";
import ProviderEditor from "./ProviderEditor.vue";
import {
  modelIds,
  createProvider,
  newProviderId,
} from "../../composables/providers.mjs";
import { apiPost } from "../../api";
import { t } from "../../i18n";
import ManageCard from "../common/ManageCard.vue";
import DeleteButton from "../common/DeleteButton.vue";
const props = defineProps({
  active: Boolean,
  refreshKey: { type: Number, default: 0 },
  references: { type: Array, default: () => [] },
  modelValue: { type: Array, default: () => [] },
  schema: { type: Object, default: () => ({}) },
});

const emit = defineEmits(["update:modelValue", "rename", "models", "jump"]);
function providerRefs(provider) {
  const keys = new Set(
    provider.models.flatMap(({ id, capabilities }) => [
      provider.name + "/" + id,
      capabilities.logical_id || id,
    ]),
  );
  return props.references.filter((r) => keys.has(r.value));
}
function removalText(provider) {
  const labels = providerRefs(provider).map((r) => r.label);
  return (
    "将从草稿中删除供应商「" +
    provider.name +
    "」及其模型关联。" +
    (labels.length ? "关联配置：" + labels.join("、") : "保存前可撤销。")
  );
}
const notify = inject("notify", () => {});

const pickerOpen = ref(false);
const duplicatingProvider = ref(null);
const providers = computed(() => props.modelValue || []);
const query = ref("");
const filtered = computed(() =>
  providers.value
    .map((item, index) => ({ item, index }))
    .filter(({ item }) =>
      [item.name, templateTitle(item.type), ...modelIds(item)]
        .join(" ")
        .toLowerCase()
        .includes(query.value?.trim().toLowerCase() || ""),
    ),
);
const templates = computed(() => props.schema?.providers?.templates || {});
function templateTitle(key) {
  return templates.value?.[key]?.name || key || "未知类型";
}

const editor = ref(null);
const editorView = ref(null);
function startCreate(type) {
  pickerOpen.value = false;
  editor.value = {
    index: -1,
    form: createProvider(type, templates.value[type]),
  };
}
function openEdit(index) {
  const item = providers.value[index];
  editor.value = {
    index,
    form: createProvider(item.type, templates.value[item.type], item),
  };
}
function closeEditor() {
  if (editorView.value?.canCloseCatalog() === false) return false;
  editor.value = null;
  return true;
}
function applyEditor(cleaned) {
  const next = [...providers.value];
  const { index } = editor.value;
  if (index >= 0) {
    const old = next[index].name;
    if (old !== cleaned.name) emit("rename", old, cleaned.name);
    next[index] = cleaned;
  } else next.push(cleaned);
  emit("update:modelValue", next);
  closeEditor();
}
const preview = computed(() => {
  const next = [...providers.value];
  if (editor.value) {
    const { index, form } = editor.value;
    next[index < 0 ? next.length : index] = form;
  }
  return next;
});
defineExpose({
  dirty: computed(() => !!editorView.value?.dirty),
  preview,
  saveEditor: () => editorView.value?.saveEditor(),
  closeEditor,
});
async function duplicateProvider(index) {
  const item = providers.value[index];
  if (!item || duplicatingProvider.value) return;

  const cloned = JSON.parse(JSON.stringify(item));
  cloned.id = newProviderId();
  for (const [key, meta] of Object.entries(templates.value[item.type].items)) {
    if (meta.secret) delete cloned.config[key];
  }
  if (templates.value[item.type]?.oauth) {
    duplicatingProvider.value = item;
    cloned.config.__oauth_id = newProviderId();
    try {
      await apiPost("page/codex-oauth/duplicate", {
        provider_id: cloned.config.__oauth_id,
        source_provider_id: item.config.__oauth_id,
      });
    } catch (error) {
      notify(error?.message || "复制供应商凭据失败", "error");
      return;
    } finally {
      duplicatingProvider.value = null;
    }
  }

  const next = [...providers.value];
  const currentIndex = next.indexOf(item);
  if (currentIndex < 0) return;
  const name = (cloned.name || "Provider") + "_copy";
  const names = new Set(next.map((provider) => provider.name));
  cloned.name = name;
  for (let suffix = 2; names.has(cloned.name); suffix += 1) {
    cloned.name = name + "_" + suffix;
  }
  next.splice(currentIndex + 1, 0, cloned);
  emit("update:modelValue", next);
}

function removeProvider(index) {
  const next = providers.value.filter((_, idx) => idx !== index);
  emit("update:modelValue", next);
}
</script>
<style scoped>
.provider-card__url {
  font-size: 13px;
  color: var(--stats-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

/* Template Picker Grid */
.template-picker-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 230px), 1fr));
  gap: 12px;
}

.template-picker-item {
  text-align: left;
  padding: 16px 18px;
  border-radius: 14px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.template-picker-item:hover {
  border-color: rgb(var(--v-theme-primary));
  background: var(--stats-soft);
}

.template-picker-item__title {
  font-size: 15px;
  font-weight: 650;
  color: var(--stats-text);
}

.template-picker-item__hint {
  margin-top: 6px;
  font-size: 13px;
  color: var(--stats-muted);
  line-height: 1.5;
}
</style>
