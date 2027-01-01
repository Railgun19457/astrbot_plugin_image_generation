<template>
  <section class="stat-card panel-card">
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

    <FormField
      kind="select"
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
        :disabled="oauthActionsDisabled || !codexAuth.callbackInput.trim()"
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
</template>
<script setup>
import { computed, inject, ref, onBeforeUnmount, onMounted } from "vue";
import { apiPost, apiGet } from "../../api";
const props = defineProps({
  config: Object,
  providers: Array,
  auth: Object,
  loading: Boolean,
});
const emit = defineEmits(["reset"]);
const codexAuth = props.auth;
const notify = inject("notify", () => {});
let disposed = false;
onBeforeUnmount(() => {
  disposed = true;
});
onMounted(() => runCodexAction("status"));
const codexAuthUrlInput = ref(null);
const oauthActionsDisabled = computed(() => !!codexAuth.busy || props.loading);
const reusableCodexCredentials = computed(() =>
  codexAuth.reusable.map((credential) => {
    const provider = props.providers.find(
      (item) => item.config.__oauth_id === credential.provider_id,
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
async function runCodexAction(action, payload = {}) {
  if (oauthActionsDisabled.value) return;

  const providerId = props.config.__oauth_id;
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
            proxy: props.config.proxy || "",
            ...payload,
          });
    if (disposed) return;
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
      emit("reset");
    }
  } catch (error) {
    if (!disposed) {
      codexAuth.error = error?.message || "授权操作失败";
    }
  } finally {
    if (!disposed) codexAuth.busy = "";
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
</script>
<style scoped>
.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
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
