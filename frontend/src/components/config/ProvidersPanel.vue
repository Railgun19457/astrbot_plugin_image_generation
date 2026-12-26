<template>
  <div class="cfg-stack">
    <ProviderTransfer v-if="!editor.open" :providers="providers" @apply="applyTemplate" />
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
                :loading="duplicatingProvider === item"
                :disabled="!!duplicatingProvider && duplicatingProvider !== item"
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
            <v-btn v-if="item.available_models?.length" size="small" variant="tonal" color="primary" @click="emit('models',item.name)">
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
                    ? codexAuth.status.email || codexAuth.status.account_id_masked
                    : "尚未授权"
              }}
            </div>
            <div v-if="codexAuth.status?.expired" class="oauth-status-box__meta">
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

        <v-select
          v-if="!codexAuth.status?.authorized && reusableCodexCredentials.length"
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

        <div v-if="!codexAuth.status?.authorized || codexAuth.authorizeUrl" class="oauth-complete-row">
          <v-textarea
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
            :disabled="oauthActionsDisabled || !codexAuth.callbackInput.trim()"
            @click="runCodexAction('complete', { input: codexAuth.callbackInput.trim() })"
          >
            完成授权
          </v-btn>
        </div>
        <div v-if="codexAuth.error" class="oauth-error-banner" role="alert">
          {{ codexAuth.error }}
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
              :disabled="editor.templateKey === 'codex_oauth' && !canFetchCodexModels"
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

        <p v-if="editor.form.cache_time" class="section-subtitle">最近成功拉取：{{new Date(editor.form.cache_time).toLocaleString()}} · 缓存随配置保存，远端下架不会删除本地模型。</p>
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
              v-if="hasField('max_retry_attempts') && editor.form.retry_policy==='legacy'"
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

      <ProviderAdvanced :form="editor.form" />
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
            <ConfigField
              v-if="editor.templateKey === 'codex_oauth' && key === 'controller_model'"
              class="codex-controller-model"
              :label="fieldLabel(key)"
              :description="fieldHint(key)"
            >
              <v-combobox
                v-model="editor.form[key]"
                :aria-label="fieldLabel(key)"
                :items="codexControllerModels"
                :placeholder="codexAuth.status?.default_controller_model || '自动选择'"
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
          点击“完成编辑”写入草稿，或直接点击顶部“保存并热生效”。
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
import { computed, inject, onBeforeUnmount, reactive, ref } from "vue";
import { apiGet, apiPost } from "../../api";
import { t } from "../../i18n";
import ProviderAdvanced from "./ProviderAdvanced.vue";
import ProviderTransfer from "./ProviderTransfer.vue";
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

const emit = defineEmits(["update:modelValue", "rename", "models"]);
const notify = inject("notify", () => {});

const pickerOpen = ref(false);
const showKeys = ref(false);
const manualModelInput = ref("");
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
  sourceUrl: "",
  models: [],
  keyword: "",
  filter: "all",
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
      ].filter((label, index, labels) => label && labels.indexOf(label) === index).join(" · "),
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
    busy: "", status: null, reusable: [], limits: null, authorizeUrl: "", callbackInput: "", error: "",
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
    const result = action === "status"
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
    if (seconds % 86400 === 0) return (seconds / 86400) + " 天额度";
    if (seconds % 3600 === 0) return (seconds / 3600) + " 小时额度";
    if (seconds % 60 === 0) return (seconds / 60) + " 分钟额度";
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

onBeforeUnmount(resetCodexAuthState);

const providers = computed(() => props.modelValue || []);
const templates = computed(
  () => props.schema?.api_providers?.templates || {},
);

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
  if (codexAuth.busy || remote.loading) return false;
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
  const version = editorVersion;
  remote.loading = true;
  remote.error = "";
  try {
    const res = await apiPost("page/providers/fetch-models", {
      provider: editor.form,
    });
    if (editorVersion !== version) return;
    if (editor.templateKey === "codex_oauth" && codexAuth.status) {
      codexAuth.status.discovered_models = res.discovered_models || [];
      codexAuth.status.default_controller_model = res.default_controller_model || "";
    }
    if (!Array.isArray(res?.models) || !res.models.length) throw Error("未获得模型，保留上次缓存");
    const previous = new Set((editor.form.model_cache || []).map(m=>m.id));
    const known = new Set([...(editor.form.discovered_ids || []), ...previous]);
    const ids = res.models.map(m=>m.id);
    const added = ids.filter(id=>!previous.has(id));
    editor.form.discovered_ids = [...new Set([...known,...ids])];
    remote.models = res.models;
    editor.form.model_cache = JSON.parse(JSON.stringify(res.models));
    editor.form.cache_time = new Date().toISOString();
    remote.sourceUrl = res?.source_url || "";
    remote.fetched = true;
    remote.filter =
      remote.models.some((m) => m.likely_image) && remote.models.length > 20
        ? "image"
        : "all";
    notify(`已拉取 ${remote.models.length} 个远程模型，其中新增 ${added.length} 个`);
  } catch (error) {
    if (editorVersion !== version) return;
    remote.error = error?.message || "拉取远程模型失败";
    notify(remote.error, "error");
  } finally {
    if (editorVersion === version) remote.loading = false;
  }
}

function buildDefaultForm(templateKey, existing = null) {
  const items = templates.value?.[templateKey]?.items || {};
  const form = { retry_policy:"legacy", ...(templateKey==="custom_http"?{request_mode:"sync"}:{}),
    ...JSON.parse(JSON.stringify(existing || {})), __template_key: templateKey };
  if (templateKey === "codex_oauth") {
    form.__oauth_id = existing?.__oauth_id || newOAuthId();
  }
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

function applyTemplate(item,index) {
  const next=[...providers.value];
  next[index<0?next.length:index]=buildDefaultForm(item.__template_key,item);
  emit("update:modelValue",next);
  notify("已写入草稿，请编辑核对后保存并热生效");
}

const originalForm = ref("");
const dirty = computed(() => editor.open &&
  (editor.index < 0 || JSON.stringify(editor.form) !== originalForm.value));
defineExpose({ dirty, saveEditor, closeEditor });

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
  if (templateKey === "codex_oauth") runCodexAction("status");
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

function saveEditor() {
  if (!canSaveEditor.value) {
    notify("请检查供应商名称、JSON 格式或等待加载结束", "error");
    return false;
  }
  const cleaned = JSON.parse(JSON.stringify(editor.form));
  cleaned.name = String(cleaned.name || "").trim();
  if (cleaned.__template_key === "codex_oauth") {
    cleaned.controller_model = String(cleaned.controller_model || "").trim();
  }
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
  try {
    for(const k of ["discovery_json","submit_json","poll_json","result_json","cancel_json","edit_json","download_headers_json"]){
      if(!cleaned[k])continue;
      const value=JSON.parse(cleaned[k]);
      if(!value||Array.isArray(value)||typeof value!=="object")throw Error(k+" 应为 JSON 对象");
    }
    if(cleaned.request_mode==="async"){
      const poll=JSON.parse(cleaned.poll_json||"{}");
      if(!JSON.parse(cleaned.submit_json||"{}").task_id_path||!poll.endpoint||!poll.status_path)throw Error("异步模式需要 task_id_path、轮询 endpoint 与 status_path");
    }
    if(providers.value.some((p,i)=>i!==editor.index&&p.name===cleaned.name))throw Error("供应商名称重复");
    for(const key of ["min_interval_ms","retry_count","retry_backoff_ms","task_timeout","max_inflight","max_requests"])if(cleaned[key]==="")delete cleaned[key];
    for(const row of Object.values(cleaned.model_profiles||{})){
      if(typeof row.parameters==="string")throw Error("扩展参数应为 JSON 对象");
      for(const key of Object.keys(row))if(row[key]==null||row[key]==="")delete row[key];
    }
  } catch(e) {notify(e.message,"error");return}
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
</style>
