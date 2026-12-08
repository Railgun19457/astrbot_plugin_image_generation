<template>
  <div class="cfg-stack">
    <!-- Provider List View -->
    <section v-if="!editor.open" class="stat-card panel-card">
      <div class="card-head">
        <div>
          <div class="eyebrow-label">Providers</div>
          <h2 class="section-title">
            {{ t("config.providers.title", "图像模型供应商") }}
          </h2>
          <p class="section-subtitle">
            {{
              t(
                "config.providers.subtitle",
                "管理所有图像生成供应商接口、API 密钥、可用模型与适配器专属参数。编辑完成后点击顶部“保存并热生效”。",
              )
            }}
          </p>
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

      <div v-if="!providers.length" class="empty-state centered">
        {{
          t(
            "config.providers.empty",
            "尚未配置任何图像供应商，点击右上角“添加供应商”开始配置。",
          )
        }}
      </div>

      <div v-else class="provider-grid">
        <div
          v-for="(item, index) in providers"
          :key="index"
          class="provider-card"
        >
          <div class="provider-card__head">
            <div class="provider-card__title-wrap">
              <div class="provider-card__name">
                {{ item.name || t("config.providers.unnamed", "未命名供应商") }}
              </div>
              <span class="provider-card__type">
                {{ templateTitle(item.__template_key) }}
              </span>
            </div>
            <div class="provider-card__actions">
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
                @click="duplicateProvider(index)"
              />
              <v-btn
                icon="$delete"
                size="small"
                variant="text"
                color="error"
                :title="t('config.common.delete', '删除')"
                @click="removeProvider(index)"
              />
            </div>
          </div>

          <div class="provider-card__meta">
            <span>
              <v-icon icon="$layers" size="16" />
              {{ (item.available_models || []).length }}
              {{ t("config.providers.modelsUnit", "个模型") }}
            </span>
            <span v-if="item.__template_key === 'codex_oauth'">
              <v-icon icon="$shield" size="16" />
              OAuth 授权（{{ item.auth_profile || "default" }}）
            </span>
            <span v-else>
              <v-icon icon="$key" size="16" />
              {{ (item.api_keys || []).length }}
              {{ t("config.providers.keysUnit", "个密钥") }}
            </span>
          </div>

          <div
            v-if="item.base_url && item.__template_key !== 'codex_oauth'"
            class="provider-card__url"
            :title="item.base_url"
          >
            {{ item.base_url }}
          </div>

          <div
            v-if="(item.capability_options || []).length"
            class="provider-card__chips"
          >
            <span
              v-for="cap in item.capability_options"
              :key="cap"
              class="cap-pill"
            >
              {{ cap }}
            </span>
          </div>

          <div
            v-if="(item.available_models || []).length"
            class="provider-card__models"
          >
            <span
              v-for="model in item.available_models.slice(0, 6)"
              :key="model"
              class="model-chip"
            >
              {{ model }}
            </span>
            <span
              v-if="item.available_models.length > 6"
              class="model-chip model-chip--more"
            >
              +{{ item.available_models.length - 6 }}
            </span>
          </div>
        </div>
      </div>
    </section>

    <!-- Cohesive Inline Provider Editor View -->
    <template v-else>
      <!-- Editor Top Header Card -->
      <section class="stat-card panel-card editor-header-card">
        <div class="editor-header">
          <div class="editor-header__left">
            <v-btn
              variant="tonal"
              rounded="lg"
              prepend-icon="$arrowLeft"
              @click="closeEditor"
            >
              返回列表
            </v-btn>
            <div>
              <div class="editor-header__title-row">
                <h2 class="section-title">
                  {{
                    editor.index >= 0
                      ? editor.form.name || "编辑供应商"
                      : "添加新供应商"
                  }}
                </h2>
                <span class="provider-card__type">
                  {{ templateTitle(editor.templateKey) }}
                </span>
              </div>
              <p v-if="templateHint(editor.templateKey)" class="section-subtitle">
                {{ templateHint(editor.templateKey) }}
              </p>
            </div>
          </div>

          <div class="editor-header__actions">
            <v-btn variant="text" rounded="lg" @click="closeEditor">
              {{ t("config.common.cancel", "取消") }}
            </v-btn>
            <v-btn
              color="primary"
              variant="flat"
              rounded="lg"
              prepend-icon="$check"
              :disabled="!canSaveEditor"
              @click="saveEditor"
            >
              {{
                editor.index >= 0
                  ? t("config.providers.applyEdit", "完成编辑")
                  : t("config.providers.applyCreate", "添加供应商")
              }}
            </v-btn>
          </div>
        </div>
      </section>

      <!-- Section 1: Connection -->
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">Connection</div>
            <h3 class="section-title">基础连接配置</h3>
            <p class="section-subtitle">
              配置供应商显示名称、接口地址与可选网络代理。
            </p>
          </div>
        </div>

        <div class="editor-grid">
          <ConfigField
            v-if="hasField('name')"
            :label="fieldLabel('name', '供应商名称')"
            :description="fieldHint('name')"
            required
          >
            <v-text-field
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
            <v-text-field
              v-model="editor.form.base_url"
              placeholder="留空使用默认地址，或填写 https://..."
              variant="outlined"
              density="comfortable"
              hide-details="auto"
            />
          </ConfigField>

          <ConfigField
            v-if="hasField('proxy')"
            :label="fieldLabel('proxy', '代理地址')"
            :description="fieldHint('proxy')"
          >
            <v-text-field
              v-model="editor.form.proxy"
              placeholder="可选，例如: http://127.0.0.1:7890"
              variant="outlined"
              density="comfortable"
              hide-details="auto"
            />
          </ConfigField>
        </div>
      </section>

      <!-- Section 2: API Keys -->
      <section v-if="hasField('api_keys')" class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">Credentials</div>
            <h3 class="section-title">
              {{ fieldLabel("api_keys", "API 密钥") }}
            </h3>
            <p class="section-subtitle">
              {{ fieldHint("api_keys") || "可添加多个密钥用于请求失败时自动轮换。" }}
            </p>
          </div>

          <div class="inline-actions">
            <v-btn
              variant="text"
              rounded="lg"
              :prepend-icon="showKeys ? '$eyeOff' : '$eye'"
              @click="showKeys = !showKeys"
            >
              {{
                showKeys
                  ? t("config.providers.hideKeys", "隐藏密钥")
                  : t("config.providers.showKeys", "显示明文")
              }}
            </v-btn>
            <v-btn
              color="primary"
              variant="tonal"
              rounded="lg"
              prepend-icon="$plus"
              @click="editor.form.api_keys.push('')"
            >
              {{ t("config.providers.addKey", "添加密钥") }}
            </v-btn>
          </div>
        </div>

        <div v-if="!editor.form.api_keys.length" class="hint-banner">
          <v-icon icon="$key" size="18" />
          <span>尚未添加 API 密钥，点击右上角“添加密钥”填写。</span>
        </div>

        <div v-else class="keys-list">
          <div
            v-for="(_, kIdx) in editor.form.api_keys"
            :key="kIdx"
            class="key-row"
          >
            <span class="key-index">#{{ kIdx + 1 }}</span>
            <v-text-field
              v-model="editor.form.api_keys[kIdx]"
              :type="showKeys ? 'text' : 'password'"
              placeholder="填写 API Key / Access Token"
              variant="outlined"
              density="comfortable"
              hide-details
            />
            <v-btn
              icon="$delete"
              size="small"
              variant="text"
              color="error"
              title="删除该密钥"
              @click="editor.form.api_keys.splice(kIdx, 1)"
            />
          </div>
        </div>
      </section>

      <!-- Section 2B: Codex OAuth Authorization -->
      <section
        v-if="editor.templateKey === 'codex_oauth'"
        class="stat-card panel-card"
      >
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">OAuth Authorization</div>
            <h3 class="section-title">OpenAI Codex 账号授权</h3>
            <p class="section-subtitle">
              通过 OpenAI OAuth2 PKCE 独立登录你的 Codex / ChatGPT 账号，授权凭据单独保存在插件数据目录，无需填写 API Key，也不依赖其他 OAuth 插件。
            </p>
          </div>

          <div class="inline-actions">
            <v-btn
              variant="text"
              rounded="lg"
              prepend-icon="$refresh"
              :loading="codexAuth.loadingStatus"
              @click="loadCodexOAuthStatus"
            >
              刷新状态
            </v-btn>
            <v-btn
              color="primary"
              variant="flat"
              rounded="lg"
              prepend-icon="$shield"
              :loading="codexAuth.starting"
              @click="startCodexOAuth"
            >
              获取授权链接
            </v-btn>
          </div>
        </div>

        <div
          class="oauth-status-box"
          :class="{
            'oauth-status-box--ok': codexAuth.status?.authorized && !codexAuth.status?.expired,
            'oauth-status-box--warn': !codexAuth.status?.authorized || codexAuth.status?.expired,
          }"
        >
          <v-icon
            :icon="
              codexAuth.status?.authorized && !codexAuth.status?.expired
                ? '$success'
                : '$alert'
            "
            size="20"
          />
          <div class="oauth-status-box__body">
            <template v-if="codexAuth.status?.authorized">
              <div class="oauth-status-box__title">
                {{
                  codexAuth.status.expired
                    ? codexAuth.status.has_refresh_token
                      ? "已授权（访问令牌已过期，将自动刷新）"
                      : "访问令牌已过期（无刷新令牌，请重新授权）"
                    : "已完成 OpenAI Codex 账号授权"
                }}
              </div>
              <div class="oauth-status-box__meta">
                <span>配置档：{{ codexAuth.status.profile || "default" }}</span>
                <span v-if="codexAuth.status.email">
                  邮箱：{{ codexAuth.status.email }}
                </span>
                <span v-if="codexAuth.status.account_id_masked">
                  账号：{{ codexAuth.status.account_id_masked }}
                </span>
                <span v-if="codexAuth.status.default_controller_model">
                  默认主控模型：{{ codexAuth.status.default_controller_model }}
                </span>
              </div>
            </template>
            <template v-else>
              <div class="oauth-status-box__title">尚未授权</div>
              <div class="oauth-status-box__meta">
                点击右上角「获取授权链接」完成浏览器登录，或直接在下方粘贴 Codex CLI 的 auth.json 导入凭据。
              </div>
            </template>
          </div>

          <div
            v-if="codexAuth.status?.authorized"
            class="inline-actions"
          >
            <v-btn
              v-if="codexAuth.status.has_refresh_token"
              size="small"
              variant="tonal"
              color="primary"
              prepend-icon="$refresh"
              :loading="codexAuth.refreshing"
              @click="refreshCodexOAuth"
            >
              刷新令牌
            </v-btn>
            <v-btn
              size="small"
              variant="tonal"
              color="error"
              prepend-icon="$delete"
              :loading="codexAuth.disconnecting"
              @click="disconnectCodexOAuth"
            >
              解除授权
            </v-btn>
          </div>
        </div>

        <div v-if="codexAuth.authorizeUrl" class="oauth-link-box">
          <div class="oauth-link-box__head">
            <span class="oauth-link-box__label">
              步骤 1：复制下方 OpenAI 登录链接，在浏览器新标签页打开并完成登录
            </span>
            <div class="inline-actions">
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
          </div>
          <textarea
            ref="codexAuthUrlInput"
            :value="codexAuth.authorizeUrl"
            readonly
            rows="3"
            class="oauth-link-box__textarea mono"
            @focus="selectCodexAuthorizeUrl"
            @click="selectCodexAuthorizeUrl"
          />
          <div class="oauth-link-box__tip">
            受插件页面沙箱限制无法直接弹出新窗口，请点击“复制链接”（或点击上方链接框后按 <code>Ctrl/Cmd + C</code>）并在新标签页打开。登录完成后浏览器会跳转到 <code>http://localhost:1455/auth/callback?code=...&amp;state=...</code>（页面打不开属正常现象），复制地址栏完整 URL 粘贴到下方即可。
          </div>
        </div>

        <div class="oauth-complete-row">
          <v-textarea
            v-model="codexAuth.callbackInput"
            label="步骤 2：粘贴回调完整 URL、code#state 或 auth.json 凭据"
            placeholder="http://localhost:1455/auth/callback?code=...&state=...  或直接粘贴 auth.json"
            variant="outlined"
            density="comfortable"
            rows="2"
            auto-grow
            hide-details="auto"
            class="mono-textarea"
          />
          <v-btn
            color="primary"
            variant="flat"
            height="44"
            rounded="lg"
            prepend-icon="$check"
            :loading="codexAuth.completing"
            :disabled="!codexAuth.callbackInput.trim()"
            @click="completeCodexOAuth"
          >
            完成授权
          </v-btn>
        </div>

        <div v-if="codexAuth.error" class="oauth-error-banner">
          <v-icon icon="$alert" size="18" />
          <span>{{ codexAuth.error }}</span>
        </div>
      </section>

      <!-- Section 3: Models & Remote Fetching -->
      <section v-if="hasField('available_models')" class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">Models</div>
            <h3 class="section-title">
              {{ fieldLabel("available_models", "可用模型列表") }}
              <span class="count-tag">
                {{ (editor.form.available_models || []).length }}
              </span>
            </h3>
            <p class="section-subtitle">
              {{
                fieldHint("available_models") ||
                "支持从供应商远程接口一键拉取模型并勾选启用，也支持手动添加自定义模型名称。"
              }}
            </p>
          </div>

          <div class="inline-actions">
            <v-btn
              color="primary"
              variant="tonal"
              rounded="lg"
              prepend-icon="$cloudDownload"
              :loading="remote.loading"
              @click="fetchRemoteModels"
            >
              {{
                remote.fetched
                  ? t("config.providers.refetchModels", "重新拉取模型")
                  : t("config.providers.fetchModels", "自动拉取模型")
              }}
            </v-btn>
          </div>
        </div>

        <!-- Current Selected Models + Manual Add -->
        <div class="manual-add-row">
          <v-text-field
            v-model="manualModelInput"
            placeholder="手动输入模型 ID，按回车添加（支持逗号分隔批量添加）"
            variant="outlined"
            density="comfortable"
            hide-details
            @keyup.enter="addManualModels"
          />
          <v-btn
            variant="tonal"
            color="primary"
            height="44"
            rounded="lg"
            prepend-icon="$plus"
            :disabled="!manualModelInput.trim()"
            @click="addManualModels"
          >
            添加模型
          </v-btn>
        </div>

        <div
          v-if="(editor.form.available_models || []).length"
          class="selected-models-wrap"
        >
          <div class="selected-models-head">
            <span class="selected-models-label">
              已启用模型（{{ editor.form.available_models.length }}）
            </span>
            <v-btn
              size="small"
              variant="text"
              color="error"
              @click="editor.form.available_models = []"
            >
              清空全部
            </v-btn>
          </div>
          <div class="selected-models-list">
            <span
              v-for="(model, mIdx) in editor.form.available_models"
              :key="`${model}-${mIdx}`"
              class="selected-model-tag"
            >
              <span class="mono">{{ model }}</span>
              <button
                type="button"
                class="selected-model-tag__remove"
                title="移除模型"
                @click="removeSelectedModel(model)"
              >
                <v-icon icon="$close" size="14" />
              </button>
            </span>
          </div>
        </div>
        <div v-else class="hint-banner">
          <v-icon icon="$layers" size="18" />
          <span>尚未添加模型，请点击“自动拉取模型”从远程选择，或在上方手动输入添加。</span>
        </div>

        <!-- Remote Fetch Error -->
        <v-alert
          v-if="remote.error"
          type="error"
          variant="tonal"
          rounded="lg"
          density="comfortable"
          class="mt-4"
          :text="remote.error"
        />

        <!-- Remote Model Picker Panel -->
        <div v-if="remote.models.length" class="remote-picker">
          <div class="remote-picker__head">
            <div>
              <div class="remote-picker__title">
                远程模型列表
                <span class="count-tag">{{ remote.models.length }}</span>
              </div>
              <div v-if="remote.sourceUrl" class="remote-picker__url mono">
                来源: {{ remote.sourceUrl }}
              </div>
            </div>

            <div class="inline-actions">
              <v-btn
                size="small"
                variant="tonal"
                color="primary"
                prepend-icon="$checkAll"
                :disabled="!filteredRemoteModels.length"
                @click="selectAllFilteredRemote"
              >
                选中当前筛选 ({{ filteredRemoteModels.length }})
              </v-btn>
              <v-btn
                size="small"
                variant="text"
                :disabled="!filteredRemoteModels.length"
                @click="unselectAllFilteredRemote"
              >
                取消当前筛选
              </v-btn>
            </div>
          </div>

          <div class="remote-picker__toolbar">
            <v-text-field
              v-model="remote.keyword"
              placeholder="搜索远程模型 ID / 归属方"
              prepend-inner-icon="$search"
              variant="outlined"
              density="comfortable"
              hide-details
              clearable
              class="remote-picker__search"
            />
            <div class="range-switch">
              <button
                v-for="tabItem in remoteFilterTabs"
                :key="tabItem.value"
                type="button"
                class="range-chip"
                :class="{ active: remote.filter === tabItem.value }"
                @click="remote.filter = tabItem.value"
              >
                {{ tabItem.label }}
              </button>
            </div>
          </div>

          <div
            v-if="!filteredRemoteModels.length"
            class="empty-state centered"
          >
            没有符合当前筛选条件的远程模型
          </div>

          <div v-else class="remote-grid stats-scroll">
            <button
              v-for="item in filteredRemoteModels"
              :key="item.id"
              type="button"
              class="remote-item"
              :class="{ 'remote-item--selected': isModelSelected(item.id) }"
              @click="toggleModelSelection(item.id)"
            >
              <span
                class="remote-item__check"
                :class="{ 'remote-item__check--on': isModelSelected(item.id) }"
              >
                <v-icon
                  v-if="isModelSelected(item.id)"
                  icon="$check"
                  size="14"
                />
              </span>
              <span class="remote-item__body">
                <span class="remote-item__id mono" :title="item.id">
                  {{ item.id }}
                </span>
                <span class="remote-item__meta">
                  <span v-if="item.likely_image" class="remote-tag remote-tag--img">
                    推荐生图
                  </span>
                  <span v-if="item.owned_by" class="remote-tag">
                    {{ item.owned_by }}
                  </span>
                </span>
              </span>
            </button>
          </div>
        </div>
      </section>

      <!-- Section 4: Capabilities & Overrides -->
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">Capabilities & Runtime</div>
            <h3 class="section-title">模型能力与超时重试</h3>
            <p class="section-subtitle">
              声明该供应商支持的生图能力，并可按需覆盖全局超时与重试次数。
            </p>
          </div>
        </div>

        <div class="editor-stack">
          <ConfigField
            v-if="hasField('capability_options')"
            :label="fieldLabel('capability_options', '模型能力')"
            :description="fieldHint('capability_options')"
          >
            <div class="cap-toggle-grid">
              <button
                v-for="opt in fieldMeta('capability_options').options || []"
                :key="opt"
                type="button"
                class="cap-toggle-pill"
                :class="{
                  'cap-toggle-pill--active':
                    (editor.form.capability_options || []).includes(opt),
                }"
                @click="toggleCapability(opt)"
              >
                <v-icon
                  :icon="
                    (editor.form.capability_options || []).includes(opt)
                      ? '$check'
                      : '$plus'
                  "
                  size="16"
                />
                <span>{{ opt }}</span>
              </button>
            </div>
          </ConfigField>

          <div class="editor-grid editor-grid--two">
            <ConfigField
              v-if="hasField('timeout')"
              :label="fieldLabel('timeout', '超时时间覆盖（秒）')"
              :description="fieldHint('timeout')"
            >
              <v-text-field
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
              :label="fieldLabel('max_retry_attempts', '重试次数覆盖')"
              :description="fieldHint('max_retry_attempts')"
            >
              <v-text-field
                v-model.number="editor.form.max_retry_attempts"
                type="number"
                :min="0"
                :max="10"
                placeholder="0 表示继承全局运行控制设置"
                variant="outlined"
                density="comfortable"
                hide-details="auto"
              />
            </ConfigField>
          </div>
        </div>
      </section>

      <!-- Section 5: Adapter-Specific Fields -->
      <section v-if="extraFieldKeys.length" class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">Adapter Options</div>
            <h3 class="section-title">
              {{ t("config.providers.extraSection", "适配器专属参数") }}
            </h3>
            <p class="section-subtitle">
              仅适用于 {{ templateTitle(editor.templateKey) }} 的专属高级参数。
            </p>
          </div>
        </div>

        <div class="editor-stack">
          <template v-for="key in extraFieldKeys" :key="key">
            <div
              v-if="fieldMeta(key).type === 'bool'"
              class="setting-switch-card"
            >
              <div class="setting-switch-card__text">
                <div class="setting-switch-card__title">
                  {{ fieldLabel(key, key) }}
                </div>
                <div
                  v-if="fieldHint(key)"
                  class="setting-switch-card__desc"
                >
                  {{ fieldHint(key) }}
                </div>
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
              <v-select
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
                fieldMeta(key).type === 'int' || fieldMeta(key).type === 'float'
              "
              :label="fieldLabel(key, key)"
              :description="fieldHint(key)"
            >
              <v-text-field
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
              <v-combobox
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
              <v-textarea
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
              <v-text-field
                v-model="editor.form[key]"
                placeholder="填写参数值"
                variant="outlined"
                density="comfortable"
                hide-details="auto"
              />
            </ConfigField>
          </template>
        </div>
      </section>

      <!-- Bottom Action Footer -->
      <div class="stat-card editor-footer-bar">
        <span class="editor-footer-bar__tip">
          点击“完成编辑”后会写入配置草稿，别忘了再点击上方“保存并热生效”。
        </span>
        <div class="inline-actions">
          <v-btn variant="text" rounded="lg" @click="closeEditor">
            {{ t("config.common.cancel", "取消") }}
          </v-btn>
          <v-btn
            color="primary"
            variant="flat"
            rounded="lg"
            prepend-icon="$check"
            :disabled="!canSaveEditor"
            @click="saveEditor"
          >
            {{
              editor.index >= 0
                ? t("config.providers.applyEdit", "完成编辑")
                : t("config.providers.applyCreate", "添加供应商")
            }}
          </v-btn>
        </div>
      </div>
    </template>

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
import { computed, inject, onBeforeUnmount, reactive, ref, watch } from "vue";
import { apiGet, apiPost } from "../../api";
import { t } from "../../i18n";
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
]);

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  schema: { type: Object, default: () => ({}) },
});

const emit = defineEmits(["update:modelValue"]);
const notify = inject("notify", () => {});

const pickerOpen = ref(false);
const showKeys = ref(false);
const manualModelInput = ref("");
const codexAuthUrlInput = ref(null);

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
  sourceUrl: "",
  models: [],
  keyword: "",
  filter: "all",
});

const codexAuth = reactive({
  loadingStatus: false,
  starting: false,
  completing: false,
  refreshing: false,
  disconnecting: false,
  authorizeUrl: "",
  callbackInput: "",
  error: "",
  status: null,
});

let codexStatusTimer = null;
let codexStatusRequestSeq = 0;

function clearCodexStatusTimer() {
  if (codexStatusTimer !== null) {
    window.clearTimeout(codexStatusTimer);
    codexStatusTimer = null;
  }
}

function resetCodexAuthState() {
  clearCodexStatusTimer();
  codexStatusRequestSeq += 1;
  codexAuth.loadingStatus = false;
  codexAuth.starting = false;
  codexAuth.completing = false;
  codexAuth.refreshing = false;
  codexAuth.disconnecting = false;
  codexAuth.authorizeUrl = "";
  codexAuth.callbackInput = "";
  codexAuth.error = "";
  codexAuth.status = null;
}

function currentCodexProfile() {
  return String(editor.form.auth_profile || "default").trim() || "default";
}

async function loadCodexOAuthStatus() {
  clearCodexStatusTimer();
  if (!editor.open || editor.templateKey !== "codex_oauth") {
    return;
  }
  const requestSeq = ++codexStatusRequestSeq;
  const profile = currentCodexProfile();
  codexAuth.loadingStatus = true;
  codexAuth.error = "";
  try {
    const status = await apiGet("page/codex-oauth/status", {
      profile,
    });
    if (
      requestSeq !== codexStatusRequestSeq ||
      !editor.open ||
      editor.templateKey !== "codex_oauth"
    ) {
      return;
    }
    codexAuth.status = status;
  } catch (error) {
    if (
      requestSeq !== codexStatusRequestSeq ||
      !editor.open ||
      editor.templateKey !== "codex_oauth"
    ) {
      return;
    }
    codexAuth.error = error?.message || "读取 Codex OAuth 状态失败";
  } finally {
    if (requestSeq === codexStatusRequestSeq) {
      codexAuth.loadingStatus = false;
    }
  }
}

async function startCodexOAuth() {
  codexAuth.starting = true;
  codexAuth.error = "";
  try {
    const res = await apiPost("page/codex-oauth/start", {
      profile: currentCodexProfile(),
    });
    codexAuth.authorizeUrl = res?.authorize_url || "";
    notify("已生成 OpenAI 授权链接，请在浏览器完成登录后粘贴回调地址");
  } catch (error) {
    codexAuth.error = error?.message || "生成授权链接失败";
    notify(codexAuth.error, "error");
  } finally {
    codexAuth.starting = false;
  }
}

function selectCodexAuthorizeUrl() {
  const el = codexAuthUrlInput.value;
  if (!el) {
    return;
  }
  el.focus();
  el.select();
  try {
    el.setSelectionRange(0, el.value.length);
  } catch {
    // Ignore selection errors on unsupported inputs.
  }
}

async function copyCodexAuthorizeUrl() {
  const url = codexAuth.authorizeUrl;
  if (!url) {
    return;
  }
  // 1. Try modern Clipboard API when allowed by origin/permissions.
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(url);
      notify("授权链接已复制到剪贴板，请在新标签页打开");
      return;
    } catch {
      // Fall through to execCommand fallback inside sandboxed iframes.
    }
  }
  // 2. Fallback to selecting the readonly textarea + execCommand("copy").
  selectCodexAuthorizeUrl();
  try {
    if (document.execCommand("copy")) {
      notify("授权链接已复制到剪贴板，请在新标签页打开");
      return;
    }
  } catch {
    // Fall through to manual copy hint with text already selected.
  }
  notify("当前沙箱环境限制自动复制，已为你全选链接，请按 Ctrl/Cmd + C 复制", "warning");
}

async function completeCodexOAuth() {
  const input = codexAuth.callbackInput.trim();
  if (!input) {
    return;
  }
  codexAuth.completing = true;
  codexAuth.error = "";
  try {
    clearCodexStatusTimer();
    const requestSeq = ++codexStatusRequestSeq;
    const res = await apiPost("page/codex-oauth/complete", {
      profile: currentCodexProfile(),
      input,
      proxy: editor.form.proxy || "",
    });
    if (
      requestSeq !== codexStatusRequestSeq ||
      !editor.open ||
      editor.templateKey !== "codex_oauth"
    ) {
      return;
    }
    codexAuth.status = res;
    codexAuth.callbackInput = "";
    codexAuth.authorizeUrl = "";
    notify("Codex OAuth 授权成功，现在可以直接拉取模型并生图");
  } catch (error) {
    codexAuth.error = error?.message || "完成授权失败";
    notify(codexAuth.error, "error");
  } finally {
    codexAuth.completing = false;
  }
}

async function refreshCodexOAuth() {
  codexAuth.refreshing = true;
  codexAuth.error = "";
  try {
    clearCodexStatusTimer();
    const requestSeq = ++codexStatusRequestSeq;
    const status = await apiPost("page/codex-oauth/refresh", {
      profile: currentCodexProfile(),
      proxy: editor.form.proxy || "",
    });
    if (
      requestSeq !== codexStatusRequestSeq ||
      !editor.open ||
      editor.templateKey !== "codex_oauth"
    ) {
      return;
    }
    codexAuth.status = status;
    notify("Codex OAuth 令牌已刷新");
  } catch (error) {
    codexAuth.error = error?.message || "刷新令牌失败";
    notify(codexAuth.error, "error");
  } finally {
    codexAuth.refreshing = false;
  }
}

async function disconnectCodexOAuth() {
  codexAuth.disconnecting = true;
  codexAuth.error = "";
  try {
    clearCodexStatusTimer();
    const requestSeq = ++codexStatusRequestSeq;
    const status = await apiPost("page/codex-oauth/disconnect", {
      profile: currentCodexProfile(),
    });
    if (
      requestSeq !== codexStatusRequestSeq ||
      !editor.open ||
      editor.templateKey !== "codex_oauth"
    ) {
      return;
    }
    codexAuth.status = status;
    codexAuth.authorizeUrl = "";
    codexAuth.callbackInput = "";
    notify("已解除 Codex OAuth 授权");
  } catch (error) {
    codexAuth.error = error?.message || "解除授权失败";
    notify(codexAuth.error, "error");
  } finally {
    codexAuth.disconnecting = false;
  }
}

watch(
  () =>
    editor.open && editor.templateKey === "codex_oauth"
      ? currentCodexProfile()
      : null,
  (val, oldVal) => {
    clearCodexStatusTimer();
    if (val === null) {
      codexStatusRequestSeq += 1;
      return;
    }
    if (oldVal === null) {
      loadCodexOAuthStatus();
      return;
    }
    codexStatusTimer = window.setTimeout(() => {
      codexStatusTimer = null;
      loadCodexOAuthStatus();
    }, 350);
  },
);

onBeforeUnmount(() => {
  clearCodexStatusTimer();
  codexStatusRequestSeq += 1;
});

const providers = computed(() => props.modelValue || []);
const templates = computed(
  () => props.schema?.api_providers?.templates || {},
);

const currentTemplateItems = computed(
  () => templates.value?.[editor.templateKey]?.items || {},
);

const extraFieldKeys = computed(() =>
  Object.keys(currentTemplateItems.value).filter((key) => !COMMON_KEYS.has(key)),
);

function templateTitle(key) {
  return templates.value?.[key]?.name || key || "未知类型";
}

function templateHint(key) {
  return templates.value?.[key]?.hint || "";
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

const selectedModelSet = computed(
  () =>
    new Set(
      (editor.form.available_models || [])
        .map((m) => String(m || "").trim())
        .filter(Boolean),
    ),
);

function isModelSelected(modelId) {
  return selectedModelSet.value.has(modelId);
}

function toggleModelSelection(modelId) {
  const list = [...(editor.form.available_models || [])];
  const idx = list.indexOf(modelId);
  if (idx >= 0) {
    list.splice(idx, 1);
  } else {
    list.push(modelId);
  }
  editor.form.available_models = list;
}

function removeSelectedModel(modelId) {
  editor.form.available_models = (editor.form.available_models || []).filter(
    (item) => item !== modelId,
  );
}

function addManualModels() {
  const raw = manualModelInput.value.trim();
  if (!raw) {
    return;
  }
  const tokens = raw
    .split(/[\n,，]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const current = [...(editor.form.available_models || [])];
  const existing = new Set(current);
  for (const token of tokens) {
    if (!existing.has(token)) {
      existing.add(token);
      current.push(token);
    }
  }
  editor.form.available_models = current;
  manualModelInput.value = "";
}

function toggleCapability(cap) {
  const list = [...(editor.form.capability_options || [])];
  const idx = list.indexOf(cap);
  if (idx >= 0) {
    list.splice(idx, 1);
  } else {
    list.push(cap);
  }
  editor.form.capability_options = list;
}

const remoteImageCount = computed(
  () => remote.models.filter((item) => item.likely_image).length,
);

const remoteSelectedCount = computed(
  () => remote.models.filter((item) => selectedModelSet.value.has(item.id)).length,
);

const remoteFilterTabs = computed(() => [
  { value: "all", label: `全部 (${remote.models.length})` },
  { value: "image", label: `推荐生图 (${remoteImageCount.value})` },
  { value: "selected", label: `已选 (${remoteSelectedCount.value})` },
]);

const filteredRemoteModels = computed(() => {
  const q = remote.keyword.trim().toLowerCase();
  return remote.models.filter((item) => {
    if (remote.filter === "image" && !item.likely_image) {
      return false;
    }
    if (remote.filter === "selected" && !selectedModelSet.value.has(item.id)) {
      return false;
    }
    if (!q) {
      return true;
    }
    return [item.id, item.name, item.owned_by]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });
});

function selectAllFilteredRemote() {
  const current = [...(editor.form.available_models || [])];
  const existing = new Set(current);
  for (const item of filteredRemoteModels.value) {
    if (!existing.has(item.id)) {
      existing.add(item.id);
      current.push(item.id);
    }
  }
  editor.form.available_models = current;
}

function unselectAllFilteredRemote() {
  const toRemove = new Set(filteredRemoteModels.value.map((item) => item.id));
  editor.form.available_models = (editor.form.available_models || []).filter(
    (id) => !toRemove.has(id),
  );
}

function resetRemoteState() {
  remote.loading = false;
  remote.fetched = false;
  remote.error = "";
  remote.sourceUrl = "";
  remote.models = [];
  remote.keyword = "";
  remote.filter = "all";
}

async function fetchRemoteModels() {
  remote.loading = true;
  remote.error = "";
  try {
    const res = await apiPost("page/providers/fetch-models", {
      provider: editor.form,
    });
    remote.models = Array.isArray(res?.models) ? res.models : [];
    remote.sourceUrl = res?.source_url || "";
    remote.fetched = true;
    remote.filter =
      remote.models.some((m) => m.likely_image) && remote.models.length > 20
        ? "image"
        : "all";
    notify(`已拉取 ${remote.models.length} 个远程模型`);
  } catch (error) {
    remote.error = error?.message || "拉取远程模型失败";
    notify(remote.error, "error");
  } finally {
    remote.loading = false;
  }
}

function buildDefaultForm(templateKey, existing = null) {
  const items = templates.value?.[templateKey]?.items || {};
  const form = { __template_key: templateKey };
  for (const [key, meta] of Object.entries(items)) {
    if (existing && key in existing) {
      form[key] = JSON.parse(JSON.stringify(existing[key]));
    } else if ("default" in meta) {
      form[key] = JSON.parse(JSON.stringify(meta.default));
    } else if (meta.type === "list") {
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

function startCreate(templateKey) {
  pickerOpen.value = false;
  showKeys.value = false;
  manualModelInput.value = "";
  resetRemoteState();
  resetCodexAuthState();
  editor.index = -1;
  editor.templateKey = templateKey;
  editor.form = buildDefaultForm(templateKey);
  if (!editor.form.name) {
    editor.form.name = templateTitle(templateKey).replace(/接口.*$/, "").trim();
  }
  editor.open = true;
}

function openEdit(index) {
  const item = providers.value[index];
  if (!item) {
    return;
  }
  showKeys.value = false;
  manualModelInput.value = "";
  resetRemoteState();
  resetCodexAuthState();
  editor.index = index;
  editor.templateKey = item.__template_key || "gemini";
  editor.form = buildDefaultForm(editor.templateKey, item);
  editor.open = true;
}

function closeEditor() {
  editor.open = false;
  resetRemoteState();
  resetCodexAuthState();
}

function duplicateProvider(index) {
  const item = providers.value[index];
  if (!item) {
    return;
  }
  const cloned = JSON.parse(JSON.stringify(item));
  cloned.name = `${cloned.name || "Provider"}_copy`;
  const next = [...providers.value];
  next.splice(index + 1, 0, cloned);
  emit("update:modelValue", next);
}

function removeProvider(index) {
  const next = providers.value.filter((_, idx) => idx !== index);
  emit("update:modelValue", next);
}

function saveEditor() {
  const cleaned = JSON.parse(JSON.stringify(editor.form));
  cleaned.name = String(cleaned.name || "").trim();
  if (Array.isArray(cleaned.api_keys)) {
    cleaned.api_keys = cleaned.api_keys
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
  const next = [...providers.value];
  if (editor.index >= 0) {
    next[editor.index] = cleaned;
  } else {
    next.push(cleaned);
  }
  emit("update:modelValue", next);
  editor.open = false;
  resetRemoteState();
}
</script>

<style scoped>
.provider-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 16px;
}

.provider-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px 22px;
  border-radius: 16px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.provider-card:hover {
  border-color: var(--stats-border-strong);
  box-shadow: 0 4px 16px rgba(15, 23, 42, 0.05);
}

.provider-card__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.provider-card__title-wrap {
  min-width: 0;
}

.provider-card__name {
  font-size: 16.5px;
  font-weight: 650;
  line-height: 1.35;
  word-break: break-word;
}

.provider-card__type {
  display: inline-flex;
  align-items: center;
  margin-top: 5px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.provider-card__actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.provider-card__meta {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  font-size: 13.5px;
  color: var(--stats-muted);
}

.provider-card__meta span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.provider-card__url {
  font-size: 13px;
  color: var(--stats-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.provider-card__chips,
.provider-card__models {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.cap-pill {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12.5px;
  background: rgba(var(--v-theme-on-surface), 0.06);
  color: var(--stats-muted);
}

.model-chip {
  padding: 4px 10px;
  border-radius: 8px;
  font-size: 12.5px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  background: var(--stats-card);
  border: 1px solid var(--stats-border);
}

.model-chip--more {
  color: var(--stats-muted);
}

/* Inline Editor */
.editor-header-card {
  padding: 20px 24px;
}

.editor-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.editor-header__left {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}

.editor-header__title-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.editor-header__title-row .provider-card__type {
  margin-top: 0;
}

.editor-header__actions,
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
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 20px;
}

.editor-grid--two {
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
}

.keys-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.key-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.key-index {
  min-width: 30px;
  font-size: 13px;
  font-weight: 600;
  color: var(--stats-muted);
  text-align: center;
}

.manual-add-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}

.manual-add-row :deep(.v-input) {
  flex: 1 1 280px;
}

.selected-models-wrap {
  padding: 16px 18px;
  border-radius: 14px;
  border: 1px solid var(--stats-border);
  background: rgba(var(--v-theme-on-surface), 0.025);
}

.selected-models-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.selected-models-label {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--stats-muted);
}

.selected-models-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.selected-model-tag {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 10px 6px 12px;
  border-radius: 10px;
  background: var(--stats-surface);
  border: 1px solid var(--stats-border-strong);
  font-size: 13px;
  color: var(--stats-text);
}

.selected-model-tag__remove {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--stats-muted);
  cursor: pointer;
}

.selected-model-tag__remove:hover {
  background: var(--stats-error-soft);
  color: rgb(var(--v-theme-error));
}

/* Remote Model Picker */
.remote-picker {
  margin-top: 20px;
  padding: 20px;
  border-radius: 16px;
  border: 1px solid rgba(var(--v-theme-primary), 0.28);
  background: rgba(var(--v-theme-primary), 0.035);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.remote-picker__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.remote-picker__title {
  font-size: 15.5px;
  font-weight: 650;
  color: var(--stats-text);
}

.remote-picker__url {
  margin-top: 3px;
  font-size: 12.5px;
  color: var(--stats-muted);
  word-break: break-all;
}

.remote-picker__toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.remote-picker__search {
  flex: 1 1 260px;
  max-width: 420px;
}

.remote-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 10px;
  max-height: 360px;
  overflow-y: auto;
  padding-right: 4px;
}

.remote-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease;
}

.remote-item:hover {
  border-color: rgb(var(--v-theme-primary));
}

.remote-item--selected {
  border-color: rgb(var(--v-theme-primary));
  background: var(--stats-soft);
}

.remote-item__check {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  margin-top: 1px;
  border-radius: 6px;
  border: 1.5px solid var(--stats-border-strong);
  background: transparent;
  color: #ffffff;
  flex-shrink: 0;
}

.remote-item__check--on {
  border-color: rgb(var(--v-theme-primary));
  background: rgb(var(--v-theme-primary));
}

.remote-item__body {
  min-width: 0;
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.remote-item__id {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--stats-text);
  word-break: break-all;
}

.remote-item__meta {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.remote-tag {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  background: rgba(var(--v-theme-on-surface), 0.07);
  color: var(--stats-muted);
}

.remote-tag--img {
  background: var(--stats-success-soft);
  color: rgb(var(--v-theme-success));
}

/* Capability Toggle Pills */
.cap-toggle-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.cap-toggle-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 40px;
  padding: 0 16px;
  border-radius: 12px;
  border: 1.5px solid var(--stats-border-strong);
  background: var(--stats-surface);
  color: var(--stats-muted);
  font-family: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    color 0.14s ease;
}

.cap-toggle-pill:hover {
  border-color: rgb(var(--v-theme-primary));
  color: var(--stats-text);
}

.cap-toggle-pill--active {
  border-color: rgb(var(--v-theme-primary));
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.mono-textarea :deep(textarea) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13.5px;
  line-height: 1.55;
}

.editor-footer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 16px 24px;
}

.editor-footer-bar__tip {
  font-size: 13.5px;
  color: var(--stats-muted);
}

/* Template Picker Grid */
.template-picker-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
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

.oauth-status-box--ok {
  border-color: rgba(var(--v-theme-success), 0.45);
}

.oauth-status-box--warn {
  border-color: rgba(var(--v-theme-warning), 0.45);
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
</style>
