<template>
  <div class="cfg-stack">
    <!-- Usage Limits -->
    <template v-if="section === 'limits'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <h2 class="section-title">使用限制与额度</h2>
        </div>

        <div class="cfg-stack">
          <ConfigField
            label="会话 UMO 黑名单"
            description="命中的会话无法使用生图功能。"
          >
            <FormField
              kind="combobox"
              v-model="umoBlacklistModel"
              :items="sessionUmoOptions"
              item-title="title"
              item-value="value"
              :return-object="false"
              placeholder="选择已知会话或直接输入 UMO 后回车"
              multiple
              chips
              closable-chips
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="使用限制白名单 UMO"
            description="命中的会话跳过黑名单、频率限制与每日额度，但仍记录每日用量。"
          >
            <FormField
              kind="combobox"
              v-model="umoWhitelistModel"
              :items="sessionUmoOptions"
              item-title="title"
              item-value="value"
              :return-object="false"
              placeholder="选择已知会话或直接输入 UMO 后回车"
              multiple
              chips
              closable-chips
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="黑名单拒绝提示"
            description="黑名单命中时返回给用户的文本，留空则静默拒绝。"
          >
            <FormField
              kind="text-field"
              v-model="config.user_limits.blacklist_block_message"
              placeholder="留空则静默拒绝"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <div class="cfg-grid">
            <ConfigField
              label="速率限制（秒）"
              description="同一会话两次请求间的最小间隔，填 0 表示不限制。"
            >
              <FormField
                kind="text-field"
                v-model.number="config.user_limits.rate_limit_seconds"
                type="number"
                :min="0"
                :max="600"
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>

            <ConfigField
              label="最大参考图大小（MB）"
              description="超过该大小的参考图将被忽略。"
            >
              <FormField
                kind="text-field"
                v-model.number="config.user_limits.max_image_size_mb"
                type="number"
                :min="1"
                :max="30"
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>
          </div>

          <div class="setting-switch-card">
            <div class="setting-switch-card__text">
              <div class="setting-switch-card__title">
                管理员无视使用限制
                <HelpTip
                  text="开启后 AstrBot 管理员可跳过黑名单、频率限制和每日额度。"
                />
              </div>
            </div>
            <v-switch
              v-model="config.user_limits.admin_bypass_limits"
              color="primary"
              inset
              hide-details
            />
          </div>

          <div class="quota-grid">
            <div class="quota-card">
              <div class="quota-card__head">
                <div class="setting-switch-card__title">
                  启用群聊每日额度
                  <HelpTip text="同群共享额度；私聊按单会话计算。" />
                </div>
                <v-switch
                  v-model="config.user_limits.enable_group_daily_limit"
                  color="primary"
                  inset
                  hide-details
                />
              </div>
              <ConfigField
                label="群聊每日额度（张）"
                :disabled="!config.user_limits.enable_group_daily_limit"
                class="mt-4"
              >
                <FormField
                  kind="text-field"
                  v-model.number="config.user_limits.group_daily_limit_count"
                  :disabled="!config.user_limits.enable_group_daily_limit"
                  type="number"
                  :min="1"
                  :max="1000"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
              </ConfigField>
            </div>

            <div class="quota-card">
              <div class="quota-card__head">
                <div class="setting-switch-card__title">
                  启用个人每日额度
                  <HelpTip
                    text="按真实发送者统计，与群聊额度同时启用时需同时满足。"
                  />
                </div>
                <v-switch
                  v-model="config.user_limits.enable_user_daily_limit"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <ConfigField
                label="个人每日额度（张）"
                :disabled="!config.user_limits.enable_user_daily_limit"
                class="mt-4"
              >
                <FormField
                  kind="text-field"
                  v-model.number="config.user_limits.user_daily_limit_count"
                  :disabled="!config.user_limits.enable_user_daily_limit"
                  type="number"
                  :min="1"
                  :max="1000"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
              </ConfigField>

              <div class="quota-card__subswitch">
                <div class="setting-switch-card__title">
                  个人每日额度跨会话共享
                  <HelpTip
                    text="同一平台实例内，同一用户在各群、频道和私聊共用一份额度。"
                  />
                </div>
                <v-switch
                  v-model="
                    config.user_limits.share_user_daily_limit_across_sessions
                  "
                  :disabled="!config.user_limits.enable_user_daily_limit"
                  color="primary"
                  inset
                  hide-details
                />
              </div>
            </div>
          </div>
        </div>
      </section>
    </template>

    <!-- Safety Audit -->
    <template v-else>
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <h2 class="section-title">安全审核</h2>
        </div>

        <ConfigField
          label="审核白名单 UMO"
          important
          description="命中的会话将跳过提示词审核与生成图片审核。"
        >
          <FormField
            kind="combobox"
            v-model="safetyWhitelistModel"
            :items="sessionUmoOptions"
            item-title="title"
            item-value="value"
            :return-object="false"
            placeholder="选择已知会话或直接输入 UMO 后回车"
            multiple
            chips
            closable-chips
            variant="outlined"
            density="comfortable"
            hide-details
          />
        </ConfigField>
      </section>

      <section class="stat-card panel-card">
        <div class="card-head compact">
          <h3 class="section-title">提示词审核</h3>
          <div class="inline-switch">
            <span class="inline-switch__label">启用 AI 提示词审核</span>
            <v-switch
              v-model="config.safety_audit.prompt_audit.enable_ai_audit"
              color="primary"
              inset
              hide-details
            />
          </div>
        </div>

        <div class="cfg-stack">
          <ConfigField
            label="屏蔽词列表"
            description="提示词包含任一屏蔽词时直接拒绝生图（无需开启 AI 审核也会生效）。"
          >
            <FormField
              kind="combobox"
              v-model="config.safety_audit.prompt_audit.blocked_words"
              placeholder="输入屏蔽词后按回车添加"
              multiple
              chips
              closable-chips
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <div class="cfg-grid">
            <ConfigField
              label="AI 审核模型"
              description="留空时使用当前会话的对话模型。"
            >
              <FormField
                kind="select"
                v-model="config.safety_audit.prompt_audit.ai_provider_id"
                :items="chatProviderOptions"
                item-title="title"
                item-value="value"
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>

            <ConfigField
              label="审核模型重试次数"
              description="AI 审核调用失败或输出格式异常时的最大重试次数。"
            >
              <FormField
                kind="text-field"
                v-model.number="
                  config.safety_audit.prompt_audit.max_retry_attempts
                "
                type="number"
                :min="1"
                :max="10"
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>
          </div>

          <ConfigField
            label="AI 提示词审核提示词"
            description="支持 {prompt} 占位符，未包含时会自动附加用户提示词。"
          >
            <FormField
              kind="textarea"
              v-model="config.safety_audit.prompt_audit.ai_prompt"
              rows="6"
              auto-grow
              variant="outlined"
              hide-details
            />
          </ConfigField>
        </div>
      </section>

      <section class="stat-card panel-card">
        <div class="card-head compact">
          <h3 class="section-title">生成图片审核</h3>
          <div class="inline-switch">
            <span class="inline-switch__label">启用 AI 图片审核</span>
            <v-switch
              v-model="config.safety_audit.image_audit.enable_ai_audit"
              color="primary"
              inset
              hide-details
            />
          </div>
        </div>

        <div class="cfg-stack">
          <div class="cfg-grid">
            <ConfigField
              label="AI 审核模型"
              description="需选择支持视觉理解的模型；留空时使用当前会话模型。"
            >
              <FormField
                kind="select"
                v-model="config.safety_audit.image_audit.ai_provider_id"
                :items="chatProviderOptions"
                item-title="title"
                item-value="value"
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>

            <ConfigField
              label="审核模型重试次数"
              description="AI 图片审核调用失败时的最大重试次数。"
            >
              <FormField
                kind="text-field"
                v-model.number="
                  config.safety_audit.image_audit.max_retry_attempts
                "
                type="number"
                :min="1"
                :max="10"
                variant="outlined"
                density="comfortable"
                hide-details
              />
            </ConfigField>
          </div>

          <ConfigField
            label="AI 图片审核提示词"
            description="仅在包含 {prompt} 时附带原始生图提示词。"
          >
            <FormField
              kind="textarea"
              v-model="config.safety_audit.image_audit.ai_prompt"
              rows="6"
              auto-grow
              variant="outlined"
              hide-details
            />
          </ConfigField>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup>
import { computed } from "vue";
import HelpTip from "../common/HelpTip.vue";
import ConfigField from "./ConfigField.vue";

const props = defineProps({
  section: { type: String, required: true },
  config: { type: Object, required: true },
  knownSessions: { type: Array, default: () => [] },
  chatProviders: { type: Array, default: () => [] },
});

const sessionUmoOptions = computed(() =>
  props.knownSessions.map((item) => ({
    title:
      item.display_name && item.display_name !== item.umo
        ? `${item.display_name} · ${item.umo}`
        : item.umo,
    value: item.umo,
  })),
);

const chatProviderOptions = computed(() => [
  { title: "跟随当前会话对话模型", value: "" },
  ...props.chatProviders.map((provider) => ({
    title: provider.label || provider.id,
    value: provider.id,
  })),
]);

function normalizeUmoList(raw) {
  return (Array.isArray(raw) ? raw : [])
    .map((item) =>
      typeof item === "string" ? item.trim() : String(item?.value || "").trim(),
    )
    .filter(Boolean);
}

const umoBlacklistModel = computed({
  get: () => props.config.user_limits.umo_blacklist || [],
  set: (val) => {
    props.config.user_limits.umo_blacklist = normalizeUmoList(val);
  },
});

const umoWhitelistModel = computed({
  get: () => props.config.user_limits.umo_whitelist || [],
  set: (val) => {
    props.config.user_limits.umo_whitelist = normalizeUmoList(val);
  },
});

const safetyWhitelistModel = computed({
  get: () => props.config.safety_audit.umo_whitelist || [],
  set: (val) => {
    props.config.safety_audit.umo_whitelist = normalizeUmoList(val);
  },
});
</script>

<style scoped>
.cfg-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 20px;
}

.inline-switch {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}

.inline-switch__label {
  font-size: 14px;
  font-weight: 600;
  color: var(--stats-text);
}

.quota-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 18px;
}

.quota-card {
  padding: 20px;
  border-radius: 16px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
}

.quota-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.quota-card__subswitch {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--stats-border);
}
</style>
