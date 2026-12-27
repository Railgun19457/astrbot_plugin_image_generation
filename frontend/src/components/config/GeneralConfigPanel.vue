<template>
  <div class="cfg-stack">
    <CommandOverview v-if="section === 'shortcuts'" :config="config" />
    <template v-else-if="section === 'tools'">
      <section class="stat-card panel-card">
        <h2 class="section-title mb-3">LLM 工具</h2>
        <div
          v-for="(desc, tool) in LLM_TOOL_OPTIONS"
          :key="tool"
          class="d-flex align-center justify-space-between py-3 border-b ga-3"
        >
          <div>
            <strong>{{ tool }}</strong>
            <div class="text-body-2 text-medium-emphasis">{{ desc }}</div>
          </div>
          <v-switch
            v-model="config.enable_llm_tool"
            color="primary"
            inset
            multiple
            :aria-label="tool"
            :value="tool"
            hide-details
            class="flex-grow-0"
          />
        </div>
      </section>
    </template>
    <template v-else-if="section === 'generation'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <h2 class="section-title">默认生图参数</h2>
          </div>
        </div>

        <div class="cfg-grid">
          <ConfigField
            label="默认宽高比"
            description="选择“不指定”时请求中不携带比例字段。"
          >
            <FormField
              kind="select"
              v-model="config.generation.default_aspect_ratio"
              :items="ASPECT_RATIO_OPTIONS"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="默认分辨率"
            description="选择“不指定”时请求中不携带分辨率字段。"
          >
            <FormField
              kind="select"
              v-model="config.generation.default_resolution"
              :items="RESOLUTION_OPTIONS"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="默认出图数量"
            description="未指定数量时单个任务默认生成的图片张数。"
          >
            <FormField
              kind="text-field"
              v-model.number="config.generation.default_image_count"
              type="number"
              :min="1"
              :max="10"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="单次最大出图数量"
            description="限制单次任务最多生成的图片数，超出自动截断。"
          >
            <FormField
              kind="text-field"
              v-model.number="config.generation.max_image_count"
              type="number"
              :min="1"
              :max="30"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="单条消息最多图片数"
            description="多图任务超出该值后自动分批发送，结果信息附在最后一批。"
          >
            <FormField
              kind="text-field"
              v-model.number="config.generation.max_images_per_message"
              type="number"
              :min="1"
              :max="30"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>
        </div>
      </section>

      <!-- Unified Start Notice & Result Metadata Card -->
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <h2 class="section-title">消息与结果展示</h2>
        </div>

        <div class="msg-blocks">
          <!-- Block A: Start Task Notice Template -->
          <div class="msg-block">
            <div class="msg-block__head">
              <div class="msg-block__title">
                开始生图提示
                <HelpTip
                  text="任务开始时发送给用户的提示模板，留空则不发送；点击下方变量芯片可快速插入。"
                />
              </div>
              <div class="msg-block__actions">
                <v-btn
                  size="x-small"
                  variant="text"
                  color="primary"
                  @click="resetStartTemplate"
                >
                  恢复默认
                </v-btn>
                <v-btn
                  v-if="config.generation.start_task_message_template"
                  size="x-small"
                  variant="text"
                  @click="config.generation.start_task_message_template = ''"
                >
                  清空（不发送）
                </v-btn>
              </div>
            </div>

            <FormField
              kind="textarea"
              v-model="config.generation.start_task_message_template"
              placeholder="留空则不发送开始提示"
              rows="3"
              auto-grow
              variant="outlined"
              hide-details
            />

            <div class="placeholder-chips">
              <button
                v-for="ph in START_PLACEHOLDERS"
                :key="ph.token"
                type="button"
                class="ph-chip"
                :title="`插入 ${ph.token}（示例：${ph.sample}）`"
                @click="insertPlaceholder(ph.token)"
              >
                <span class="ph-chip__label">{{ ph.label }}</span>
                <code class="ph-chip__token">{{ ph.token }}</code>
              </button>
            </div>

            <div class="msg-preview">
              <span class="msg-preview__tag">开始提示预览</span>
              <pre v-if="startMessagePreview" class="msg-preview__body">{{
                startMessagePreview
              }}</pre>
              <span v-else class="msg-preview__empty">
                当前留空，开始生图时不发送提示消息
              </span>
            </div>
          </div>

          <v-divider />

          <!-- Block B: Result Info Metadata -->
          <div class="msg-block">
            <div class="msg-block__head">
              <div class="msg-block__title">
                完成结果附带信息
                <HelpTip
                  text="生图成功后附带展示在图片下方的元信息；“用量”仅在开启每日额度时显示。"
                />
              </div>
              <div class="msg-block__actions">
                <v-btn
                  size="x-small"
                  variant="text"
                  color="primary"
                  @click="
                    config.generation.result_info_items = [
                      ...RESULT_INFO_OPTIONS,
                    ]
                  "
                >
                  全选
                </v-btn>
                <v-btn
                  v-if="config.generation.result_info_items?.length"
                  size="x-small"
                  variant="text"
                  @click="config.generation.result_info_items = []"
                >
                  全不选
                </v-btn>
              </div>
            </div>

            <div class="result-pills">
              <button
                v-for="item in RESULT_INFO_ITEMS"
                :key="item.value"
                type="button"
                class="result-pill"
                :class="{
                  'result-pill--active': isResultItemSelected(item.value),
                }"
                @click="toggleResultItem(item.value)"
              >
                <span class="result-pill__check" aria-hidden="true">
                  {{ isResultItemSelected(item.value) ? "✓" : "" }}
                </span>
                <span class="result-pill__text">{{ item.label }}</span>
              </button>
            </div>

            <div class="msg-preview">
              <span class="msg-preview__tag">结果附带信息预览</span>
              <pre v-if="resultInfoPreview" class="msg-preview__body">{{
                resultInfoPreview
              }}</pre>
              <span v-else class="msg-preview__empty">
                未勾选任何项，完成后仅发送图片不附带文字信息
              </span>
            </div>
          </div>
        </div>
      </section>

      <section class="stat-card panel-card">
        <h2 class="section-title mb-4">结果投递</h2>
        <v-radio-group v-model="config.generation.agent_delivery" hide-details>
          <v-radio
            v-for="item in delivery"
            :key="item.title"
            :value="item.value"
            color="primary"
            class="border rounded-lg pa-3 mb-2"
            :class="{
              'bg-surface-light':
                item.value === config.generation.agent_delivery,
            }"
          >
            <template #label
              ><div>
                {{ item.title }}
                <div class="text-body-2 text-medium-emphasis">
                  {{ item.text }}
                </div>
              </div></template
            >
          </v-radio>
        </v-radio-group>
      </section>
    </template>

    <!-- Runtime Control -->
    <template v-else-if="section === 'runtime'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <h2 class="section-title">运行控制</h2>
          </div>
        </div>

        <div class="cfg-grid">
          <ConfigField
            label="默认超时时间（秒）"
            description="单次模型请求超时时间，供应商配置可单独覆盖。"
          >
            <FormField
              kind="text-field"
              v-model.number="config.generation_runtime.timeout"
              type="number"
              :min="1"
              :max="600"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="最大并发生图请求数"
            description="同时调用图像接口的 HTTP 请求上限。"
          >
            <FormField
              kind="text-field"
              v-model.number="config.generation_runtime.max_concurrent_tasks"
              type="number"
              :min="1"
              :max="100"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="最大并发完整生图任务数"
            description="同时运行的完整生图任务数（工作协程数），修改后热生效。"
          >
            <FormField
              kind="text-field"
              v-model.number="
                config.generation_runtime.max_running_generation_tasks
              "
              type="number"
              :min="1"
              :max="20"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="最大排队生图任务数"
            description="队列满时会拒绝新任务，不包含正在运行中的任务。"
          >
            <FormField
              kind="text-field"
              v-model.number="
                config.generation_runtime.max_queued_generation_tasks
              "
              type="number"
              :min="1"
              :max="100"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>
        </div>

        <div class="switch-grid">
          <div class="setting-switch-card">
            <div class="setting-switch-card__text">
              <div class="setting-switch-card__title">
                打印调试请求日志
                <HelpTip
                  text="在 debug 日志中打印脱敏摘要后的 JSON 请求与响应结构。"
                />
              </div>
            </div>
            <v-switch
              v-model="config.generation_runtime.debug_request_logging"
              color="primary"
              inset
              hide-details
            />
          </div>

          <div class="setting-switch-card">
            <div class="setting-switch-card__text">
              <div class="setting-switch-card__title">
                向用户显示详细错误信息
                <HelpTip
                  text="开启后失败提示包含脱敏后的远端错误详情，关闭时仅展示错误类型与状态码。"
                />
              </div>
            </div>
            <v-switch
              v-model="config.generation_runtime.show_user_error_details"
              color="primary"
              inset
              hide-details
            />
          </div>
        </div>

      </section>
    </template>

    <!-- Usage Limits -->
    <template v-else-if="section === 'limits'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <h2 class="section-title">使用限制与额度</h2>
          </div>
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
                <div>
                  <div class="setting-switch-card__title">
                    启用群聊每日额度
                    <HelpTip text="同群共享额度；私聊按单会话计算。" />
                  </div>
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
                <div>
                  <div class="setting-switch-card__title">
                    启用个人每日额度
                    <HelpTip
                      text="按真实发送者统计，与群聊额度同时启用时需同时满足。"
                    />
                  </div>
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
                <div>
                  <div class="setting-switch-card__title">
                    个人每日额度跨会话共享
                    <HelpTip
                      text="同一平台实例内，同一用户在各群、频道和私聊共用一份额度。"
                    />
                  </div>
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
    <template v-else-if="section === 'safety'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <h2 class="section-title">安全审核</h2>
          </div>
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
          <div>
            <h3 class="section-title">提示词审核</h3>
          </div>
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
          <div>
            <h3 class="section-title">生成图片审核</h3>
          </div>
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

    <!-- Tools & Persistence (including Reload Resume!) -->
    <template v-else-if="section === 'tools_history'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <h2 class="section-title">插件重载后继续任务 <HelpTip text="重启后继续排队和运行中的任务，保留参考图、生成进度和唤醒上下文。"/></h2>
          </div>
          <div class="inline-switch">
            <span class="inline-switch__label">开启重载恢复</span>
            <v-switch
              v-model="config.generation_task_history.resume_tasks_on_reload"
              color="primary"
              inset
              hide-details
            />
          </div>
        </div>

        <div class="cfg-grid">
          <ConfigField
            label="恢复任务最大有效期（分钟）"
            description="创建时间超过该时长的积压任务在重启时自动取消，防止停机很久后误发旧图；填 0 表示不限制。"
            :disabled="!config.generation_task_history.resume_tasks_on_reload"
          >
            <FormField
              kind="text-field"
              v-model.number="
                config.generation_task_history.resume_task_max_age_minutes
              "
              :disabled="!config.generation_task_history.resume_tasks_on_reload"
              type="number"
              :min="0"
              :max="1440"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>
        </div>
      </section>

      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <h2 class="section-title">任务历史与图片持久化</h2>
          </div>
        </div>

        <div class="switch-grid">
          <div class="setting-switch-card">
            <div class="setting-switch-card__text">
              <div class="setting-switch-card__title">持久化生图任务历史 <HelpTip text="关闭后保留已有历史，未结算额度另存恢复记录。"/></div>
            </div>
            <v-switch
              v-model="
                config.generation_task_history.enable_generation_task_history
              "
              color="primary"
              inset
              hide-details
            />
          </div>

          <div class="setting-switch-card">
            <div class="setting-switch-card__text">
              <div class="setting-switch-card__title">
                持久化生成的图片
                <HelpTip
                  text="开启后写入插件数据目录 generated_images，不会随临时目录清理。"
                />
              </div>
            </div>
            <v-switch
              v-model="config.generation_task_history.persist_generated_images"
              color="primary"
              inset
              hide-details
            />
          </div>
        </div>

        <div class="cfg-grid mt-5">
          <ConfigField
            label="任务历史保留条数"
            description="活跃任务不会因历史裁剪被删除。"
          >
            <FormField
              kind="text-field"
              v-model.number="
                config.generation_task_history.generation_task_history_limit
              "
              type="number"
              :min="100"
              :max="5000"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="任务历史保留天数"
            description="填 0 表示不按时间清理，仅按条数限制。"
          >
            <FormField
              kind="text-field"
              v-model.number="
                config.generation_task_history
                  .generation_task_history_retention_days
              "
              type="number"
              :min="0"
              :max="365"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="持久化图片数量上限"
            description="超出后按生成时间删除最旧图片；填 0 表示不限制。"
          >
            <FormField
              kind="text-field"
              v-model.number="
                config.generation_task_history.persisted_image_limit
              "
              type="number"
              :min="0"
              :max="10000"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup>
import HelpTip from "../common/HelpTip.vue";
import CommandOverview from "./CommandOverview.vue";
import { computed } from "vue";
import {
  ASPECT_RATIOS as ASPECT_RATIO_OPTIONS,
  RESOLUTIONS as RESOLUTION_OPTIONS,
} from "../../utils";
import ConfigField from "./ConfigField.vue";

const RESULT_INFO_OPTIONS = ["耗时", "模型", "生成数量", "用量", "任务ID"];
const RESULT_INFO_ITEMS = [
  { value: "耗时", label: "耗时", sample: "📊 耗时: 4.28s" },
  { value: "模型", label: "模型", sample: "🤖 模型: GPT Image 2" },
  { value: "生成数量", label: "生成数量", sample: "🖼️ 数量: 2张" },
  { value: "任务ID", label: "任务ID", sample: "🧾 任务ID: a1b2c3d4" },
  { value: "用量", label: "用量", sample: "📈 今日用量: 3/10" },
];
const DEFAULT_START_TEMPLATE =
  "已开始生图任务{reference_images_block}{preset_block}{persona_block}{image_count_block} [任务ID: {task_id}]";
const delivery = [
  {
    title: "AI 决定",
    value: true,
    text: "同时启用生图和任务工具时，任务完成后唤醒 AI。否则由插件直接发送。",
  },
  {
    title: "插件直接发送",
    value: false,
    text: "任务完成后直接将图片发到当前会话。",
  },
];
const LLM_TOOL_OPTIONS = {
  生图工具: "生成图片或编辑参考图",
  预设查询工具: "查看可用预设",
  生图任务工具: "查询生图任务和生成结果",
  预设编辑工具: "管理提示词预设",
};
const START_PLACEHOLDERS = [
  { token: "{task_id}", label: "任务ID", sample: "a1b2c3d4" },
  { token: "{model}", label: "模型", sample: "GPT Image 2" },
  { token: "{mode}", label: "模式", sample: "图生图" },
  { token: "{image_count_block}", label: "数量块", sample: "[数量: 2张]" },
  {
    token: "{reference_images_block}",
    label: "参考图",
    sample: "[1张参考图]",
  },
  { token: "{preset_block}", label: "预设", sample: "[预设: 手办化]" },
  { token: "{persona_block}", label: "人设", sample: "[人设: 小明]" },
  { token: "{aspect_ratio}", label: "比例", sample: "16:9" },
  { token: "{resolution}", label: "分辨率", sample: "2K" },
];

const props = defineProps({
  section: { type: String, required: true },
  config: { type: Object, required: true },
  availableModels: { type: Array, default: () => [] },
  knownSessions: { type: Array, default: () => [] },
  chatProviders: { type: Array, default: () => [] },
});

const modelSelectItems = computed(() => [
  { title: "自动使用首个可用模型", value: "" },
  ...props.availableModels.map((model) => ({ title: model, value: model })),
]);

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

function insertPlaceholder(placeholder) {
  const current = String(
    props.config.generation.start_task_message_template || "",
  );
  props.config.generation.start_task_message_template = `${current}${placeholder}`;
}

function resetStartTemplate() {
  props.config.generation.start_task_message_template = DEFAULT_START_TEMPLATE;
}

function isResultItemSelected(val) {
  return (props.config.generation.result_info_items || []).includes(val);
}

function toggleResultItem(val) {
  const list = [...(props.config.generation.result_info_items || [])];
  const idx = list.indexOf(val);
  if (idx >= 0) list.splice(idx, 1);
  else list.push(val);
  props.config.generation.result_info_items = list;
}

const startMessagePreview = computed(() => {
  const raw = String(
    props.config.generation.start_task_message_template || "",
  ).trim();
  if (!raw) return "";
  let out = raw;
  for (const ph of START_PLACEHOLDERS) {
    out = out.replaceAll(ph.token, ph.sample);
  }
  return out;
});

const resultInfoPreview = computed(() => {
  const selected = new Set(props.config.generation.result_info_items || []);
  return RESULT_INFO_ITEMS.filter((item) => selected.has(item.value))
    .map((item) => item.sample)
    .join("\n");
});
</script>

<style scoped>
.cfg-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 20px;
}

.switch-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 16px;
  margin-top: 20px;
}

.cfg-subblock {
  margin-top: 22px;
}

.msg-blocks {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.msg-block {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.msg-block__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.msg-block__title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 15px;
  font-weight: 700;
}

.msg-block__actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.placeholder-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.ph-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 9px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  font-size: 12.5px;
  cursor: pointer;
  transition:
    background-color 0.14s ease,
    border-color 0.14s ease;
}

.ph-chip:hover {
  background: var(--stats-soft);
  border-color: rgb(var(--v-theme-primary));
}

.ph-chip__label {
  color: var(--stats-text);
  font-weight: 600;
}

.ph-chip__token {
  color: rgb(var(--v-theme-primary));
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}

.result-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.result-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  border-radius: 11px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
  font-size: 13.5px;
  font-weight: 600;
  color: var(--stats-text);
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    color 0.14s ease;
}

.result-pill:hover {
  border-color: var(--stats-border-strong);
}

.result-pill--active {
  border-color: rgb(var(--v-theme-primary));
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.result-pill__check {
  width: 18px;
  height: 18px;
  border-radius: 6px;
  border: 1px solid var(--stats-border-strong);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  background: rgb(var(--v-theme-surface));
}

.result-pill--active .result-pill__check {
  border-color: rgb(var(--v-theme-primary));
  background: rgb(var(--v-theme-primary));
  color: rgb(var(--v-theme-on-primary));
}

.msg-preview {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--stats-border);
  background: var(--stats-surface);
}

.msg-preview__tag {
  font-size: 11.5px;
  font-weight: 700;
  color: var(--stats-muted);
}

.msg-preview__body {
  margin: 0;
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--stats-text);
}

.msg-preview__empty {
  font-size: 13px;
  color: var(--stats-muted);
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
