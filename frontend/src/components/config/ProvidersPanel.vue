<template>
  <div class="cfg-stack">
    <!-- Provider List View -->
    <section v-if="!editor.open" class="stat-card panel-card">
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
          :key="index"
          :title="item.name || t('config.providers.unnamed', '未命名供应商')"
          :badge="templateTitle(item.__template_key)"
          :chips="item.available_models || []"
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
              :disabled="
                !!duplicatingProvider && duplicatingProvider !== item
              "
              @click="duplicateProvider(index)"
            />
            <DeleteButton
              label="删除"
              :confirm="removalText(item)"
              @remove="removeProvider(index)"
            />
          </template>

          <template #meta>
            <v-btn
              v-if="item.available_models?.length"
              size="small"
              variant="tonal"
              color="primary"
              @click="emit('models', item.name)"
            >
              <v-icon icon="$layers" size="16" class="mr-1" />管理
              {{ (item.available_models || []).length }}
              {{ t("config.providers.modelsUnit", "个模型") }}
            </v-btn>
            <span v-else>暂未启用模型</span>
            <span v-if="item.__template_key === 'codex_oauth'">
              <v-icon icon="$shield" size="16" />
              OAuth 授权
            </span>
            <span v-else>
              <v-icon icon="$key" size="16" />
              {{ (item.api_keys || []).length }}
              {{ t("config.providers.keysUnit", "个密钥") }}
            </span>
          </template>

          <template #extra>
            <div
              v-if="item.base_url && item.__template_key !== 'codex_oauth'"
              class="provider-card__url"
              :title="item.base_url"
            >
              {{ item.base_url }}
            </div>
          </template>
        </ManageCard>
      </div>
    </section>

    <!-- Cohesive Inline Provider Editor View -->
    <template v-else>
      <DetailHeader
        :title="
          editor.index >= 0
            ? editor.form.name || '编辑供应商'
            : '添加新供应商'
        "
        :badge="templateTitle(editor.templateKey)"
        @back="dirty ? saveEditor() : closeEditor()"
      >
        <template #actions>
          <v-btn variant="text" @click="closeEditor">{{
            editor.index < 0 ? "取消添加" : "撤销本次编辑"
          }}</v-btn>
        </template>
      </DetailHeader>

      <div class="d-flex align-center flex-wrap ga-2"><v-tabs v-model="page" color="primary"
        ><v-tab value="basic">基础配置</v-tab
        ><v-tab value="advanced">高级配置</v-tab></v-tabs
      ><v-spacer/><RefMenu v-if="providers[editor.index]" :items="providerRefs(providers[editor.index])" @jump="emit('jump',$event)"/></div>
      <template v-if="page === 'basic'">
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
                remote.loading ||
                (editor.templateKey === 'codex_oauth' && !canFetchCodexModels)
              "
              @click="fetchRemoteModels(true)"
              >测试列表连接</v-btn
            >
          </div>

          <div class="editor-grid">
            <ConfigField
              v-if="hasField('name')"
              :label="fieldLabel('name', '供应商名称')"
              :description="fieldHint('name')"
              required
            >
              <FormField
                kind="text-field"
                v-model="editor.form.name"
                placeholder="例如: OpenAI官方 / 中转站A"
                variant="outlined"
                density="comfortable"
                hide-details="auto"
              />
            </ConfigField>

            <ConfigField
              v-if="hasField('base_url')"
              :label="fieldLabel('base_url', '接口地址')"
              :description="fieldHint('base_url')"
            >
              <FormField
                kind="text-field"
                v-model="editor.form.base_url"
                placeholder="留空使用默认地址，或填写 https://..."
                variant="outlined"
                density="comfortable"
                hide-details="auto"
              />
            </ConfigField>
          </div>
        </section>

        <ProviderKeys
          v-if="hasField('api_keys')"
          :keys="editor.form.api_keys"
        />

        <section
          v-if="editor.templateKey === 'codex_oauth'"
          class="stat-card panel-card"
        >
          <div class="card-head compact">
            <h3 class="section-title">OpenAI Codex 账号授权</h3>
            <v-btn
              color="primary"
              variant="tonal"
              rounded="lg"
              prepend-icon="$shield"
              :loading="codexAuth.busy === 'start'"
              :disabled="oauthActionsDisabled"
              @click="runCodexAction('start')"
            >
              {{ codexAuth.status?.authorized ? "重新登录" : "获取授权链接" }}
            </v-btn>
          </div>

          <div class="oauth-status-box" aria-live="polite">
            <div class="oauth-status-box__body">
              <div class="oauth-status-box__title">
                {{
                  codexAuth.busy === "status"
                    ? "正在读取授权状态"
                    : codexAuth.status?.authorized
                      ? codexAuth.status.email ||
                        codexAuth.status.account_id_masked
                      : "尚未授权"
                }}
              </div>
              <div
                v-if="codexAuth.status?.expired"
                class="oauth-status-box__meta"
              >
                {{
                  codexAuth.status.has_refresh_token
                    ? "访问令牌已过期，使用时会自动刷新"
                    : "访问令牌已过期，请重新登录"
                }}
              </div>
            </div>

            <div v-if="codexAuth.status?.authorized" class="inline-actions">
              <v-btn
                size="small"
                variant="tonal"
                :loading="codexAuth.busy === 'usage'"
                :disabled="oauthActionsDisabled"
                @click="runCodexAction('usage')"
              >
                查询 Codex 额度
              </v-btn>
              <v-btn
                v-if="codexAuth.status.has_refresh_token"
                size="small"
                variant="text"
                prepend-icon="$refresh"
                :loading="codexAuth.busy === 'refresh'"
                :disabled="oauthActionsDisabled"
                @click="runCodexAction('refresh')"
              >
                刷新令牌
              </v-btn>
              <v-btn
                size="small"
                variant="text"
                color="error"
                :loading="codexAuth.busy === 'disconnect'"
                :disabled="oauthActionsDisabled"
                @click="runCodexAction('disconnect')"
              >
                解除授权
              </v-btn>
            </div>
          </div>

          <div v-if="codexAuth.limits" class="codex-usage" aria-live="polite">
            <p v-if="!codexAuth.limits.length" class="codex-usage__empty">
              当前账号未返回额度数据。
            </p>
            <dl v-else class="codex-usage__windows">
              <div v-for="limit in codexAuth.limits" :key="limit.key">
                <dt>{{ usageWindowLabel(limit) }}</dt>
                <dd>
                  <strong>剩余 {{ limit.remaining_percent }}%</strong>
                  <span v-if="limit.reset_at > 0">
                    {{ formatUsageReset(limit.reset_at) }} 重置
                  </span>
                </dd>
              </div>
            </dl>
          </div>

          <FormField
            kind="select"
            v-if="
              !codexAuth.status?.authorized && reusableCodexCredentials.length
            "
            class="oauth-reuse"
            label="使用已有登录"
            :items="reusableCodexCredentials"
            :loading="codexAuth.busy === 'reuse'"
            :disabled="oauthActionsDisabled"
            variant="outlined"
            density="comfortable"
            hide-details="auto"
            @update:model-value="reuseCodexCredentials"
          />

          <div v-if="codexAuth.authorizeUrl" class="oauth-link-box">
            <div class="oauth-link-box__head">
              <span class="oauth-link-box__label">在新标签页打开登录链接</span>
              <v-btn
                size="small"
                color="primary"
                variant="tonal"
                prepend-icon="$copy"
                @click="copyCodexAuthorizeUrl"
              >
                复制链接
              </v-btn>
            </div>
            <textarea
              ref="codexAuthUrlInput"
              :value="codexAuth.authorizeUrl"
              aria-label="OpenAI 登录链接"
              readonly
              rows="2"
              class="oauth-link-box__textarea mono"
              @focus="$event.target.select()"
            />
            <div class="oauth-link-box__tip">
              登录后复制浏览器地址栏的完整回调地址，粘贴到下方。回调页面可能无法打开。
            </div>
          </div>

          <div
            v-if="!codexAuth.status?.authorized || codexAuth.authorizeUrl"
            class="oauth-complete-row"
          >
            <FormField
              kind="textarea"
              v-model="codexAuth.callbackInput"
              label="回调地址或 auth.json"
              variant="outlined"
              density="comfortable"
              rows="2"
              hide-details="auto"
              class="mono-textarea"
            />
            <v-btn
              color="primary"
              variant="flat"
              height="44"
              rounded="lg"
              :loading="codexAuth.busy === 'complete'"
              :disabled="
                oauthActionsDisabled || !codexAuth.callbackInput.trim()
              "
              @click="
                runCodexAction('complete', {
                  input: codexAuth.callbackInput.trim(),
                })
              "
            >
              完成授权
            </v-btn>
          </div>
          <div v-if="codexAuth.error" class="oauth-error-banner" role="alert">
            {{ codexAuth.error }}
          </div>
        </section>

        <section
          v-if="hasField('workflow_file')"
          class="stat-card panel-card"
        >
          <div class="card-head compact">
            <div class="d-flex align-center ga-2 flex-wrap">
              <h3 class="section-title">
                {{ fieldLabel("workflow_file", "工作流文件") }}
              </h3>
              <HelpTip
                v-if="fieldHint('workflow_file')"
                :text="fieldHint('workflow_file')"
              />
              <v-chip
                size="x-small"
                variant="tonal"
                :color="activeWorkflowPath ? 'success' : 'warning'"
              >
                {{ activeWorkflowPath ? "已上传" : "未上传" }}
              </v-chip>
            </div>
            <div class="inline-actions">
              <v-btn
                color="primary"
                variant="tonal"
                rounded="lg"
                prepend-icon="$upload"
                :loading="workflowUpload.busy"
                @click="triggerWorkflowUpload"
              >
                {{ activeWorkflowPath ? "重新上传" : "上传工作流 JSON" }}
              </v-btn>
              <v-btn
                v-if="activeWorkflowPath"
                size="small"
                variant="text"
                color="error"
                prepend-icon="$delete"
                :disabled="workflowUpload.busy"
                @click="clearWorkflowFile"
              >
                移除
              </v-btn>
            </div>
          </div>

          <input
            ref="workflowFileInput"
            type="file"
            accept=".json,application/json"
            class="sr-only"
            @change="handleWorkflowFileSelect"
          />

          <div
            class="workflow-dropzone"
            :class="{
              'workflow-dropzone--filled': Boolean(activeWorkflowPath),
              'workflow-dropzone--dragging': workflowUpload.dragging,
            }"
            :role="activeWorkflowPath ? undefined : 'button'"
            :tabindex="activeWorkflowPath ? undefined : 0"
            @click="!activeWorkflowPath && triggerWorkflowUpload()"
            @keydown.enter.prevent="!activeWorkflowPath && triggerWorkflowUpload()"
            @dragover.prevent="workflowUpload.dragging = true"
            @dragleave.prevent="workflowUpload.dragging = false"
            @drop.prevent="handleWorkflowDrop"
          >
            <template v-if="activeWorkflowPath">
              <v-icon icon="$success" color="success" size="22" />
              <div class="workflow-dropzone__body">
                <div class="workflow-dropzone__name">
                  {{ workflowFileName(activeWorkflowPath) }}
                </div>
                <div class="workflow-dropzone__meta">
                  <span class="mono">{{ activeWorkflowPath }}</span>
                  <span v-if="activeWorkflowMeta">
                    {{ activeWorkflowMeta.nodeCount }} 个节点 ·
                    {{ formatFileSize(activeWorkflowMeta.size) }}
                  </span>
                </div>
              </div>
            </template>
            <template v-else>
              <v-icon icon="$upload" color="primary" size="22" />
              <div class="workflow-dropzone__body">
                <div class="workflow-dropzone__name">
                  点击右上角按钮或将 .json 文件拖拽到此处
                </div>
                <div class="workflow-dropzone__meta">
                  仅支持 ComfyUI「导出（API）」生成的 API 格式 JSON（上限 5MB）
                </div>
              </div>
            </template>
          </div>

          <div v-if="workflowUpload.error" class="oauth-error-banner">
            <v-icon icon="$alert" size="18" />
            <span>{{ workflowUpload.error }}</span>
          </div>
        </section>

        <!-- Section 3: Models & Remote Fetching -->
        <section
          v-if="hasField('available_models')"
          class="stat-card panel-card"
        >
          <div class="card-head compact">
            <div>
              <h3 class="section-title">
                接入模型
                <span class="count-tag">
                  {{ (editor.form.available_models || []).length }}
                </span>
              </h3>
            </div>

            <div class="inline-actions">
              <v-btn
                color="primary"
                variant="tonal"
                rounded="lg"
                prepend-icon="$cloudDownload"
                :loading="remote.loading"
                :disabled="
                  editor.templateKey === 'codex_oauth' && !canFetchCodexModels
                "
                @click="fetchRemoteModels()"
              >
                刷新模型
              </v-btn>
            </div>
          </div>

          <FormField
            kind="combobox"
            class="model-picker"
            aria-label="搜索或输入模型 ID"
            :model-value="editor.form.available_models"
            multiple
            chips
            closable-chips
            :items="remote.models.map((m) => m.id)"
            :return-object="false"
            :hide-selected="false"
            :delimiters="[',', '，']"
            placeholder="搜索或输入模型 ID"
            @update:model-value="setModels"
            @paste="pasteModels"
          >
            <template #item="{ props: option, item }"
              ><v-list-item
                v-bind="option"
                :subtitle="
                  editor.form.available_models?.includes(item.value)
                    ? '已接入'
                    : undefined
                "
            /></template>
            <template #chip="{ props, item }"
              ><v-chip
                v-bind="props"
                :color="missing.includes(item.value) ? 'warning' : undefined"
                >{{ item.value
                }}{{
                  missing.includes(item.value) ? " · 远端未找到" : ""
                }}</v-chip
              ></template
            >
          </FormField>
          <v-alert
            v-if="remote.error"
            type="warning"
            variant="tonal"
            class="mt-3"
            >{{ remote.error }}</v-alert
          >
        </section>
      </template>
      <template v-else>
        <section class="stat-card panel-card">
          <h3 class="section-title mb-4">网络连接</h3>
          <div class="editor-stack">
            <div class="editor-grid editor-grid--two">
              <ConfigField
                v-if="hasField('proxy')"
                :label="fieldLabel('proxy', '代理地址')"
                :description="fieldHint('proxy')"
              >
                <FormField
                  kind="text-field"
                  v-model="editor.form.proxy"
                  placeholder="可选，例如: http://127.0.0.1:7890"
                  variant="outlined"
                  density="comfortable"
                  hide-details="auto"
                />
              </ConfigField>
              <ConfigField
                v-if="hasField('timeout')"
                :label="fieldLabel('timeout', '超时时间覆盖（秒）')"
                :description="fieldHint('timeout')"
              >
                <FormField
                  kind="text-field"
                  v-model.number="editor.form.timeout"
                  type="number"
                  :min="0"
                  :max="600"
                  placeholder="0 表示继承全局运行控制设置"
                  variant="outlined"
                  density="comfortable"
                  hide-details="auto"
                />
              </ConfigField>

              <ConfigField
                v-if="hasField('max_retry_attempts')"
                label="最多尝试次数（含首次）"
                description="覆盖全局原地尝试次数：填 0 继承全局设置，填 1 表示禁用原地重试。"
              >
                <FormField
                  kind="text-field"
                  v-model.number="editor.form.max_retry_attempts"
                  type="number"
                  :min="0"
                  :max="10"
                  placeholder="0 表示继承全局设置"
                  variant="outlined"
                  density="comfortable"
                  hide-details="auto"
                />
              </ConfigField>
            </div>
          </div>
        </section>

        <ProviderAdvanced :form="editor.form" />
        <!-- Section 5: Adapter-Specific Fields -->
        <section v-if="extraFieldKeys.length" class="stat-card panel-card">
          <h3 class="section-title mb-4">协议专属参数</h3>
          <div class="editor-stack">
            <template v-for="key in extraFieldKeys" :key="key">
              <ConfigField
                v-if="
                  editor.templateKey === 'codex_oauth' &&
                  key === 'controller_model'
                "
                class="codex-controller-model"
                :label="fieldLabel(key)"
                :description="fieldHint(key)"
              >
                <FormField
                  kind="combobox"
                  v-model="editor.form[key]"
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

              <div
                v-else-if="fieldMeta(key).type === 'bool'"
                class="setting-switch-card"
              >
                <div class="d-flex ga-2 align-center">
                  <div class="setting-switch-card__title">
                    {{ fieldLabel(key, key) }}
                  </div>
                  <HelpTip v-if="fieldHint(key)" :text="fieldHint(key)" />
                </div>
                <v-switch
                  v-model="editor.form[key]"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <ConfigField
                v-else-if="
                  fieldMeta(key).type === 'string' &&
                  Array.isArray(fieldMeta(key).options)
                "
                :label="fieldLabel(key, key)"
                :description="fieldHint(key)"
              >
                <FormField
                  kind="select"
                  v-model="editor.form[key]"
                  :items="selectOptionsForField(key)"
                  item-title="title"
                  item-value="value"
                  variant="outlined"
                  density="comfortable"
                  hide-details="auto"
                />
              </ConfigField>

              <ConfigField
                v-else-if="
                  fieldMeta(key).type === 'int' ||
                  fieldMeta(key).type === 'float'
                "
                :label="fieldLabel(key, key)"
                :description="fieldHint(key)"
              >
                <FormField
                  kind="text-field"
                  v-model.number="editor.form[key]"
                  type="number"
                  :min="fieldMeta(key).slider?.min"
                  :max="fieldMeta(key).slider?.max"
                  :step="fieldMeta(key).slider?.step || 1"
                  variant="outlined"
                  density="comfortable"
                  hide-details="auto"
                />
              </ConfigField>

              <ConfigField
                v-else-if="fieldMeta(key).type === 'list'"
                :label="fieldLabel(key, key)"
                :description="fieldHint(key)"
              >
                <FormField
                  kind="combobox"
                  v-model="editor.form[key]"
                  :items="fieldMeta(key).options || []"
                  placeholder="输入后按回车添加"
                  multiple
                  chips
                  closable-chips
                  variant="outlined"
                  density="comfortable"
                  hide-details="auto"
                />
              </ConfigField>

              <ConfigField
                v-else-if="
                  fieldMeta(key).editor_mode || fieldMeta(key).type === 'text'
                "
                :label="fieldLabel(key, key)"
                :description="fieldHint(key)"
                :badge="fieldMeta(key).editor_language === 'json' ? 'JSON' : ''"
                :error="jsonError(key)"
              >
                <FormField
                  kind="textarea"
                  v-model="editor.form[key]"
                  :placeholder="
                    fieldMeta(key).editor_language === 'json'
                      ? '填写合法的 JSON 内容'
                      : '填写内容'
                  "
                  rows="6"
                  auto-grow
                  variant="outlined"
                  hide-details
                  :class="{ 'mono-textarea': fieldMeta(key).editor_mode }"
                />
              </ConfigField>

              <ConfigField
                v-else
                :label="fieldLabel(key, key)"
                :description="fieldHint(key)"
              >
                <FormField
                  kind="text-field"
                  v-model="editor.form[key]"
                  placeholder="填写参数值"
                  variant="outlined"
                  density="comfortable"
                  hide-details="auto"
                />
              </ConfigField>
            </template>
          </div></section></template
    ></template>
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
import RefMenu from "./RefMenu.vue";
import ManageCard from "../common/ManageCard.vue";
import DetailHeader from "../common/DetailHeader.vue";
import HelpTip from "../common/HelpTip.vue";
import ProviderKeys from "./ProviderKeys.vue";
import { useProviderDiscovery } from "../../composables/useProviderDiscovery";
import DeleteButton from "../common/DeleteButton.vue";
import { computed, inject, onBeforeUnmount, reactive, ref } from "vue";
import { apiGet, apiPost, uploadFile } from "../../api";
import { t } from "../../i18n";
import ProviderAdvanced from "./ProviderAdvanced.vue";

import ConfigField from "./ConfigField.vue";

const COMMON_KEYS = new Set([
  "name",
  "base_url",
  "proxy",
  "api_keys",
  "available_models",
  "capability_options",
  "timeout",
  "max_retry_attempts",
  "workflow_file",
]);

const props = defineProps({
  references: { type: Array, default: () => [] },
  modelValue: { type: Array, default: () => [] },
  schema: { type: Object, default: () => ({}) },
});

const emit = defineEmits(["update:modelValue", "rename", "models", "jump"]);
function providerRefs(provider) {
  const keys = new Set(
    (provider.available_models || []).flatMap((id) => [
      provider.name + "/" + id,
      provider.model_profiles?.[id]?.logical_id || id,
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

const page = ref("basic");
function setModels(values) {
  editor.form.available_models = [
    ...new Set(
      values
        .flatMap((v) => v.split(/[,，\n]+/))
        .map((v) => v.trim())
        .filter(Boolean),
    ),
  ];
}
function pasteModels(event) {
  const text = event.clipboardData.getData("text");
  if (!/[,，\n]/.test(text)) return;
  event.preventDefault();
  setModels([...(editor.form.available_models || []), text]);
}
const codexAuthUrlInput = ref(null);
const duplicatingProvider = ref(null);

const editor = reactive({
  open: false,
  index: -1,
  templateKey: "",
  form: {},
});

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

let editorVersion = 0;

const oauthActionsDisabled = computed(() => !!codexAuth.busy || remote.loading);
const canFetchCodexModels = computed(
  () => !codexAuth.busy && !!codexAuth.status?.authorized,
);
const codexControllerModels = computed(
  () => codexAuth.status?.discovered_models || [],
);
const reusableCodexCredentials = computed(() =>
  codexAuth.reusable.map((credential) => {
    const provider = props.modelValue.find(
      (item) => item.__oauth_id === credential.provider_id,
    );
    return {
      title: [
        credential.email || credential.account_id_masked,
        provider?.name || credential.account_id_masked,
      ]
        .filter(
          (label, index, labels) => label && labels.indexOf(label) === index,
        )
        .join(" · "),
      value: credential.provider_id,
    };
  }),
);

function newOAuthId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

function resetCodexAuthState() {
  editorVersion += 1;
  Object.assign(codexAuth, {
    busy: "",
    status: null,
    reusable: [],
    limits: null,
    authorizeUrl: "",
    callbackInput: "",
    error: "",
  });
}

async function runCodexAction(action, payload = {}) {
  if (oauthActionsDisabled.value) return;
  const version = editorVersion;
  const providerId = editor.form.__oauth_id;
  const path = "page/codex-oauth/" + action;
  codexAuth.busy = action;
  codexAuth.error = "";
  if (action === "usage") codexAuth.limits = null;
  try {
    const result =
      action === "status"
        ? await apiGet(path, { provider_id: providerId })
        : await apiPost(path, {
            provider_id: providerId,
            proxy: editor.form.proxy || "",
            ...payload,
          });
    if (editorVersion !== version) return;
    if (action === "usage") {
      codexAuth.limits = result.limits || [];
      return;
    }
    codexAuth.reusable = result.reusable_credentials || [];
    if (action === "start") {
      codexAuth.authorizeUrl = result.authorize_url;
      codexAuth.callbackInput = "";
      return;
    }
    codexAuth.status = result;
    if (["complete", "reuse", "disconnect"].includes(action)) {
      codexAuth.limits = null;
      codexAuth.authorizeUrl = "";
      codexAuth.callbackInput = "";
      resetRemoteState();
    }
  } catch (error) {
    if (editorVersion === version) {
      codexAuth.error = error?.message || "授权操作失败";
    }
  } finally {
    if (editorVersion === version) codexAuth.busy = "";
  }
}

function usageWindowLabel(limit) {
  const seconds = limit.limit_window_seconds;
  if (seconds > 0) {
    if (seconds % 86400 === 0) return seconds / 86400 + " 天额度";
    if (seconds % 3600 === 0) return seconds / 3600 + " 小时额度";
    if (seconds % 60 === 0) return seconds / 60 + " 分钟额度";
  }
  return limit.key === "primary_window" ? "主要额度" : "次要额度";
}

function formatUsageReset(seconds) {
  return new Date(seconds * 1000).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

function reuseCodexCredentials(sourceId) {
  if (sourceId) runCodexAction("reuse", { source_provider_id: sourceId });
}

async function copyCodexAuthorizeUrl() {
  const url = codexAuth.authorizeUrl;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(url);
      notify("已复制登录链接");
      return;
    }
  } catch {
    // Sandboxed plugin pages may block clipboard access.
  }
  const input = codexAuthUrlInput.value;
  if (!input) return;
  input.focus();
  input.select();
  try {
    if (document.execCommand("copy")) {
      notify("已复制登录链接");
      return;
    }
  } catch {
    // The selected text can still be copied manually.
  }
  notify("已选中登录链接，请按 Ctrl/Cmd + C 复制");
}

onBeforeUnmount(() => {
  resetCodexAuthState();
  resetWorkflowUploadState();
});

const workflowFileInput = ref(null);
const workflowUpload = reactive({
  busy: false,
  dragging: false,
  error: "",
  meta: {},
});

const activeWorkflowPath = computed(() => {
  const raw = editor.form.workflow_file;
  if (Array.isArray(raw)) {
    return raw.find((item) => typeof item === "string" && item.trim())?.trim() || "";
  }
  return typeof raw === "string" ? raw.trim() : "";
});

const activeWorkflowMeta = computed(
  () => workflowUpload.meta[activeWorkflowPath.value] || null,
);

function resetWorkflowUploadState() {
  workflowUpload.busy = false;
  workflowUpload.dragging = false;
  workflowUpload.error = "";
}

function workflowFileName(path) {
  return String(path || "").split(/[\\/]/).pop() || path;
}

function formatFileSize(bytes) {
  const value = Number(bytes || 0);
  if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(2)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${value} B`;
}

function triggerWorkflowUpload() {
  if (workflowUpload.busy) return;
  workflowFileInput.value?.click();
}

async function uploadWorkflowFile(file) {
  if (!file || workflowUpload.busy) return;
  workflowUpload.error = "";
  if (!String(file.name || "").toLowerCase().endsWith(".json")) {
    workflowUpload.error = "请选择 .json 格式的 ComfyUI API 工作流文件";
    notify(workflowUpload.error, "error");
    return;
  }
  if (file.size > 5 * 1024 * 1024) {
    workflowUpload.error = "工作流文件超过大小限制 (5MB)";
    notify(workflowUpload.error, "error");
    return;
  }
  const version = editorVersion;
  workflowUpload.busy = true;
  try {
    const res = await uploadFile("page/config/files/upload/comfyui_workflow", file);
    if (version !== editorVersion || !editor.open) return;
    if (!res?.path) throw new Error("未取得工作流文件路径");
    editor.form.workflow_file = [res.path];
    workflowUpload.meta[res.path] = {
      nodeCount: Number(res.node_count || 0),
      size: Number(res.size || file.size || 0),
    };
    notify(
      res.node_count
        ? `已上传工作流（${res.node_count} 个节点），保存配置后生效`
        : "已上传工作流文件，保存配置后生效",
    );
  } catch (error) {
    if (version !== editorVersion) return;
    workflowUpload.error = error?.message || "上传工作流文件失败";
    notify(workflowUpload.error, "error");
  } finally {
    if (version === editorVersion) {
      workflowUpload.busy = false;
    }
  }
}

async function handleWorkflowFileSelect(event) {
  const file = event?.target?.files?.[0];
  if (event?.target) event.target.value = "";
  if (file) await uploadWorkflowFile(file);
}

async function handleWorkflowDrop(event) {
  workflowUpload.dragging = false;
  const file = event?.dataTransfer?.files?.[0];
  if (file) await uploadWorkflowFile(file);
}

function clearWorkflowFile() {
  editor.form.workflow_file = [];
  workflowUpload.error = "";
}

const providers = computed(() => props.modelValue || []);
const query = ref("");
const filtered = computed(() =>
  providers.value
    .map((item, index) => ({ item, index }))
    .filter(({ item }) =>
      [
        item.name,
        templateTitle(item.__template_key),
        ...(item.available_models || []),
      ]
        .join(" ")
        .toLowerCase()
        .includes(query.value?.trim().toLowerCase() || ""),
    ),
);
const templates = computed(() => props.schema?.api_providers?.templates || {});

const currentTemplateItems = computed(
  () => templates.value?.[editor.templateKey]?.items || {},
);

const extraFieldKeys = computed(() =>
  Object.keys(currentTemplateItems.value).filter(
    (key) => !COMMON_KEYS.has(key),
  ),
);

function templateTitle(key) {
  return templates.value?.[key]?.name || key || "未知类型";
}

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

function selectOptionsForField(key) {
  const meta = fieldMeta(key);
  const options = meta.options || [];
  const labels = meta.labels || [];
  return options.map((val, idx) => ({
    value: val,
    title: labels[idx] || (val === "" ? "默认 / 不发送" : String(val)),
  }));
}

function jsonError(key) {
  const meta = fieldMeta(key);
  if (meta.editor_language !== "json") {
    return "";
  }
  const raw = String(editor.form[key] || "").trim();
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
  if (codexAuth.busy || remote.loading || workflowUpload.busy) return false;
  if (!String(editor.form.name || "").trim()) {
    return false;
  }
  for (const key of extraFieldKeys.value) {
    if (jsonError(key)) {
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
  () => editorVersion,
);
function buildDefaultForm(templateKey, existing = null) {
  const items = templates.value?.[templateKey]?.items || {};
  const form = {
    ...(templateKey === "custom_http" ? { request_mode: "sync" } : {}),
    ...JSON.parse(JSON.stringify(existing || {})),
    __template_key: templateKey,
  };
  delete form.schedule_group;
  delete form.retry_policy;
  delete form.retry_count;
  if (templateKey === "codex_oauth") {
    form.__oauth_id = existing?.__oauth_id || newOAuthId();
  }
  for (const [key, meta] of Object.entries(items)) {
    if (existing && key in existing) {
      if (meta.type === "file") {
        const val = existing[key];
        form[key] = Array.isArray(val)
          ? JSON.parse(JSON.stringify(val))
          : typeof val === "string" && val.trim()
            ? [val.trim()]
            : [];
      } else {
        form[key] = JSON.parse(JSON.stringify(existing[key]));
      }
    } else if ("default" in meta) {
      form[key] = JSON.parse(JSON.stringify(meta.default));
    } else if (meta.type === "list" || meta.type === "file") {
      form[key] = [];
    } else if (meta.type === "bool") {
      form[key] = false;
    } else if (meta.type === "int" || meta.type === "float") {
      form[key] = 0;
    } else {
      form[key] = "";
    }
  }
  return form;
}

const originalForm = ref("");
const dirty = computed(
  () =>
    editor.open &&
    (editor.index < 0 || JSON.stringify(editor.form) !== originalForm.value),
);
function providerDraft() {
  const result = JSON.parse(JSON.stringify(editor.form));
  if (editor.index >= 0 && originalForm.value) {
    const original = JSON.parse(originalForm.value);
    const stored = providers.value[editor.index];
    for (const k of Object.keys(result)) {
      if (
        !Object.hasOwn(stored, k) &&
        JSON.stringify(result[k]) === JSON.stringify(original[k])
      )
        delete result[k];
    }
  }
  return result;
}
const preview = computed(() => {
  const result = [...providers.value];
  result[editor.index < 0 ? result.length : editor.index] = providerDraft();
  return result;
});
defineExpose({ preview, dirty, saveEditor, closeEditor });

function startCreate(templateKey) {
  pickerOpen.value = false;

  page.value = "basic";
  resetRemoteState();
  resetCodexAuthState();
  resetWorkflowUploadState();
  editor.index = -1;
  editor.templateKey = templateKey;
  editor.form = buildDefaultForm(templateKey);
  if (!editor.form.name) {
    editor.form.name = templateTitle(templateKey)
      .replace(/接口.*$/, "")
      .trim();
  }
  editor.open = true;
  if (templateKey === "codex_oauth") runCodexAction("status");
}

function openEdit(index) {
  const item = providers.value[index];
  if (!item) {
    return;
  }

  page.value = "basic";
  resetRemoteState();
  resetCodexAuthState();
  resetWorkflowUploadState();
  editor.index = index;
  editor.templateKey = item.__template_key || "gemini";
  editor.form = buildDefaultForm(editor.templateKey, item);
  originalForm.value = JSON.stringify(editor.form);
  if (Array.isArray(item.model_cache) && item.model_cache.length) {
    remote.models = item.model_cache;
    remote.fetched = true;
  }
  editor.open = true;
  if (editor.templateKey === "codex_oauth") runCodexAction("status");
}

function closeEditor() {
  editor.open = false;
  resetRemoteState();
  resetCodexAuthState();
  resetWorkflowUploadState();
}

async function duplicateProvider(index) {
  const item = providers.value[index];
  if (!item || duplicatingProvider.value) return;

  const cloned = JSON.parse(JSON.stringify(item));
  if (item.__template_key === "codex_oauth") {
    duplicatingProvider.value = item;
    cloned.__oauth_id = newOAuthId();
    try {
      await apiPost("page/codex-oauth/duplicate", {
        provider_id: cloned.__oauth_id,
        source_provider_id: item.__oauth_id,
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

function saveEditor(silent = false) {
  if (!canSaveEditor.value) {
    if (!silent) notify("请检查供应商名称、JSON 格式或等待加载结束", "error");
    return false;
  }
  const cleaned = providerDraft();
  cleaned.name = String(cleaned.name || "").trim();
  if (cleaned.__template_key === "codex_oauth") {
    cleaned.controller_model = String(cleaned.controller_model || "").trim();
  }
  if (Array.isArray(cleaned.api_keys)) {
    cleaned.api_keys = cleaned.api_keys
      .map((item) => String(item || "").trim())
      .filter(Boolean);
  }
  if (Array.isArray(cleaned.workflow_file)) {
    cleaned.workflow_file = cleaned.workflow_file
      .map((item) => String(item || "").trim())
      .filter(Boolean);
  }
  if (Array.isArray(cleaned.available_models)) {
    cleaned.available_models = [
      ...new Set(
        cleaned.available_models
          .map((item) => String(item || "").trim())
          .filter(Boolean),
      ),
    ];
  }
  // Coerce integer lists such as success_status_codes.
  for (const [key, meta] of Object.entries(currentTemplateItems.value)) {
    if (
      meta.type === "list" &&
      meta.items_type === "int" &&
      Array.isArray(cleaned[key])
    ) {
      cleaned[key] = cleaned[key]
        .map((v) => Number.parseInt(String(v), 10))
        .filter((v) => Number.isFinite(v));
    }
  }
  try {
    for (const k of [
      "discovery_json",
      "submit_json",
      "poll_json",
      "result_json",
      "cancel_json",
      "edit_json",
      "download_headers_json",
    ]) {
      if (!cleaned[k]) continue;
      const value = JSON.parse(cleaned[k]);
      if (!value || Array.isArray(value) || typeof value !== "object")
        throw Error(k + " 应为 JSON 对象");
    }
    if (cleaned.request_mode === "async") {
      const poll = JSON.parse(cleaned.poll_json || "{}");
      if (
        !JSON.parse(cleaned.submit_json || "{}").task_id_path ||
        !poll.endpoint ||
        !poll.status_path
      )
        throw Error("异步模式需要 task_id_path、轮询 endpoint 与 status_path");
    }
    if (
      providers.value.some(
        (p, i) => i !== editor.index && p.name === cleaned.name,
      )
    )
      throw Error("供应商名称重复");
    for (const key of [
      "min_interval_ms",
      "retry_backoff_ms",
      "task_timeout",
      "max_inflight",
      "max_requests",
    ])
      if (cleaned[key] === "" || cleaned[key] === 0) delete cleaned[key];
    delete cleaned.schedule_group;
    delete cleaned.retry_policy;
    delete cleaned.retry_count;
    for (const row of Object.values(cleaned.model_profiles || {})) {
      if (typeof row.parameters === "string")
        throw Error("扩展参数应为 JSON 对象");
      for (const key of Object.keys(row))
        if (row[key] == null || row[key] === "") delete row[key];
    }
  } catch (e) {
    if (!silent) notify(e.message, "error");
    return false;
  }
  const next = [...providers.value];
  if (editor.index >= 0) {
    const old = next[editor.index].name;
    if (old && old !== cleaned.name) emit("rename", old, cleaned.name);
    next[editor.index] = cleaned;
  } else {
    next.push(cleaned);
  }
  emit("update:modelValue", next);
  closeEditor();
  return true;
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

.model-picker :deep(.v-field__input) {
  max-height: 220px;
  overflow: auto;
}
.model-picker :deep(.v-chip__content) {
  overflow: hidden;
  display: block;
  text-overflow: ellipsis;
}

/* Inline Editor */
.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.editor-stack {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.editor-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  gap: 20px;
}

.editor-grid--two {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
}

.mono-textarea :deep(textarea) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13.5px;
  line-height: 1.55;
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

.oauth-status-box {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--stats-border);
  background: var(--stats-soft);
  flex-wrap: wrap;
}

.oauth-reuse {
  margin: 12px 0;
}

.codex-usage {
  margin-top: 12px;
}

.codex-usage__windows {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
  gap: 12px;
}

.codex-usage__windows > div {
  padding: 10px 14px;
  border: 1px solid var(--stats-border);
  border-radius: 10px;
}

.codex-usage__windows dt,
.codex-usage__windows span,
.codex-usage__empty {
  color: var(--stats-muted);
  font-size: 12.5px;
}

.codex-usage__windows dd {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
  margin-top: 4px;
}

.oauth-status-box__body {
  flex: 1 1 260px;
  min-width: 0;
}

.oauth-status-box__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--stats-text);
}

.oauth-status-box__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--stats-muted);
}

.oauth-link-box {
  margin-top: 14px;
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.oauth-link-box__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.oauth-link-box__label {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--stats-text);
}

.oauth-link-box__textarea {
  width: 100%;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--stats-border);
  background: var(--stats-soft);
  font-size: 12px;
  line-height: 1.5;
  word-break: break-all;
  color: var(--stats-text);
  resize: none;
  outline: none;
}

.oauth-link-box__textarea:focus {
  border-color: rgb(var(--v-theme-primary));
}

.oauth-link-box__tip {
  font-size: 12.5px;
  color: var(--stats-muted);
  line-height: 1.5;
}

.oauth-complete-row {
  margin-top: 14px;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
}

.oauth-complete-row > :first-child {
  flex: 1 1 320px;
}

.oauth-error-banner {
  margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-radius: 10px;
  border: 1px solid rgba(var(--v-theme-error), 0.45);
  color: rgb(var(--v-theme-error));
  font-size: 13px;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}

.workflow-dropzone {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px dashed var(--stats-border);
  background: var(--stats-soft);
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.workflow-dropzone--filled {
  border-style: solid;
  cursor: default;
}

.workflow-dropzone--dragging {
  border-color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.08);
}

.workflow-dropzone__body {
  flex: 1 1 0;
  min-width: 0;
}

.workflow-dropzone__name {
  font-size: 14px;
  font-weight: 600;
  color: var(--stats-text);
  overflow-wrap: anywhere;
}

.workflow-dropzone__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--stats-muted);
  overflow-wrap: anywhere;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
</style>
