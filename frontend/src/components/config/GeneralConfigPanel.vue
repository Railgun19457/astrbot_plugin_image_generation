<template>
  <div class="cfg-stack">
    <!-- Generation & LLM Tools -->
    <template v-if="section === 'tools'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">LLM Tools</div>
            <h2 class="section-title">LLM 工具开关</h2>
            <p class="section-subtitle">
              控制注册给对话模型的生图相关工具（与 AstrBot 插件面板设置双向同步），保存后即时热生效，无需重载插件。
            </p>
          </div>
        </div>

        <div class="toggle-pill-row">
          <button
            v-for="tool in LLM_TOOL_OPTIONS"
            :key="tool"
            type="button"
            class="toggle-pill"
            :class="{
              'toggle-pill--active': (config.enable_llm_tool || []).includes(
                tool,
              ),
            }"
            @click="toggleListItem(config, 'enable_llm_tool', tool)"
          >
            <v-icon
              :icon="
                (config.enable_llm_tool || []).includes(tool)
                  ? '$check'
                  : '$plus'
              "
              size="16"
            />
            <span>{{ tool }}</span>
          </button>
        </div>
        <v-switch v-model="config.generation.agent_delivery" class="mt-4" color="primary" hide-details label="由 AI 决定何时发送结果" />
        <p class="section-subtitle">默认开启。生图和任务工具同时启用时，后台任务完成后唤醒 AI 决定是否发图。关闭此选项或停用任务工具后，由插件直接发图。若未收到图片，可发送 /生图重发 任务ID。</p>
      </section>
      <section class="stat-card panel-card">
        <div class="eyebrow-label">Commands</div>
        <h2 class="section-title mb-4">生图指令</h2>
        <v-combobox v-model="config.model_routing.command_aliases" label="通用别名" multiple chips closable-chips variant="outlined" density="comfortable" hint="输入后按回车，不带 /。模型指令在模型管理中设置，模板指令在预设和人设页设置。" persistent-hint />
      </section>
    <CommandOverview :config="config" />
    </template>
    <template v-else-if="section === 'generation'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">Generation</div>
            <h2 class="section-title">生成与结果设置</h2>
            <p class="section-subtitle">
              配置默认出图参数、结果元信息展示以及任务开始提示模板。
            </p>
          </div>
        </div>

        <div class="cfg-grid">
          <ConfigField
            label="默认宽高比"
            description="选择“不指定”时请求中不携带比例字段。"
          >
            <v-select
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
            <v-select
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
            <v-text-field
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
            <v-text-field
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
            <v-text-field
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

        <div class="cfg-subblock">
          <ConfigField
            label="显示结果信息"
            description="生图成功后附加展示的元信息；“用量”仅在开启每日额度时显示。"
          >
            <div class="toggle-pill-row">
              <button
                v-for="item in RESULT_INFO_OPTIONS"
                :key="item"
                type="button"
                class="toggle-pill"
                :class="{
                  'toggle-pill--active': (
                    config.generation.result_info_items || []
                  ).includes(item),
                }"
                @click="
                  toggleListItem(config.generation, 'result_info_items', item)
                "
              >
                <v-icon
                  :icon="
                    (config.generation.result_info_items || []).includes(item)
                      ? '$check'
                      : '$plus'
                  "
                  size="16"
                />
                <span>{{ item }}</span>
              </button>
            </div>
          </ConfigField>
        </div>

        <div class="cfg-subblock">
          <ConfigField
            label="开始生图任务提示模板"
            description="任务开始时发送的提示，留空则不发送。点击下方占位符可快速插入。"
          >
            <v-textarea
              v-model="config.generation.start_task_message_template"
              placeholder="例如: 已开始生图任务{image_count_block} [任务ID: {task_id}]"
              rows="3"
              auto-grow
              variant="outlined"
              hide-details
            />
            <div class="placeholder-chips">
              <button
                v-for="ph in START_PLACEHOLDERS"
                :key="ph"
                type="button"
                class="ph-chip"
                @click="insertPlaceholder(ph)"
              >
                {{ ph }}
              </button>
            </div>
          </ConfigField>
        </div>
      </section>
    </template>

    <!-- Runtime Control -->
    <template v-else-if="section === 'runtime'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">Runtime</div>
            <h2 class="section-title">运行控制</h2>
            <p class="section-subtitle">
              配置全局超时、重试、并发队列上限、错误展示及不可重试过滤规则。
            </p>
          </div>
        </div>

        <div class="cfg-grid">
          <ConfigField
            label="默认超时时间（秒）"
            description="单次模型请求超时时间，供应商配置可单独覆盖。"
          >
            <v-text-field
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
            label="默认重试次数"
            description="单次模型请求失败后的最大重试次数，供应商配置可单独覆盖。"
          >
            <v-text-field
              v-model.number="config.generation_runtime.max_retry_attempts"
              type="number"
              :min="0"
              :max="10"
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>

          <ConfigField
            label="最大并发生图请求数"
            description="同时调用图像接口的 HTTP 请求上限。"
          >
            <v-text-field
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
            <v-text-field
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
            <v-text-field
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
              <div class="setting-switch-card__title">打印调试请求日志</div>
              <div class="setting-switch-card__desc">
                在 debug 日志中打印脱敏摘要后的 JSON 请求与响应结构。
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
              <div class="setting-switch-card__title">向用户显示详细错误信息</div>
              <div class="setting-switch-card__desc">
                开启后失败提示包含脱敏后的远端错误详情，关闭时仅展示错误类型与状态码。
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

        <div class="cfg-subblock">
          <ConfigField
            label="不可重试 HTTP 状态码"
            description="命中这些 HTTP 状态码时立即失败，不再重试（输入数字后按回车）。"
          >
            <v-combobox
              v-model="nonRetryableCodesModel"
              placeholder="例如: 400, 401, 403"
              multiple
              chips
              closable-chips
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>
        </div>

        <div class="cfg-subblock">
          <ConfigField
            label="不可重试错误关键词"
            description="错误文本包含任一关键词时立即失败，不再重试。"
          >
            <v-combobox
              v-model="config.generation_runtime.non_retryable_error_keywords"
              placeholder="输入关键词后按回车添加"
              multiple
              chips
              closable-chips
              variant="outlined"
              density="comfortable"
              hide-details
            />
          </ConfigField>
        </div>
      </section>
    </template>

    <!-- Usage Limits -->
    <template v-else-if="section === 'limits'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div>
            <div class="eyebrow-label">Usage Limits</div>
            <h2 class="section-title">使用限制与额度</h2>
            <p class="section-subtitle">
              配置会话黑白名单、速率限制、参考图大小及群聊/个人每日额度。黑白名单支持从已知会话下拉选择或直接输入 UMO。
            </p>
          </div>
        </div>

        <div class="cfg-stack">
          <ConfigField
            label="会话 UMO 黑名单"
            description="命中的会话无法使用生图功能。"
          >
            <v-combobox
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
            <v-combobox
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
            <v-text-field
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
              <v-text-field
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
              <v-text-field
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
              <div class="setting-switch-card__title">管理员无视使用限制</div>
              <div class="setting-switch-card__desc">
                开启后 AstrBot 管理员可跳过黑名单、频率限制和每日额度。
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
                  <div class="setting-switch-card__title">启用群聊每日额度</div>
                  <div class="setting-switch-card__desc">
                    同群共享额度；私聊按单会话计算。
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
                <v-text-field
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
                  <div class="setting-switch-card__title">启用个人每日额度</div>
                  <div class="setting-switch-card__desc">
                    按真实发送者统计，与群聊额度同时启用时需同时满足。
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
                <v-text-field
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
                  </div>
                  <div class="setting-switch-card__desc">
                    同一平台实例内，同一用户在各群、频道和私聊共用一份额度。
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
            <div class="eyebrow-label">Safety Audit</div>
            <h2 class="section-title">安全审核</h2>
            <p class="section-subtitle">
              配置审核白名单、屏蔽词、AI 提示词审核与 AI 图片内容审核。
            </p>
          </div>
        </div>

        <ConfigField
          label="审核白名单 UMO"
          description="命中的会话将跳过提示词审核与生成图片审核。"
        >
          <v-combobox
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
            <div class="eyebrow-label">Prompt Audit</div>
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
            <v-combobox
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
              <v-select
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
              <v-text-field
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
            <v-textarea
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
            <div class="eyebrow-label">Image Audit</div>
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
              <v-select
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
              <v-text-field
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
            <v-textarea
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
            <div class="eyebrow-label">Reload Resume</div>
            <h2 class="section-title">插件重载后继续任务</h2>
            <p class="section-subtitle">
              开启后，插件重载或 AstrBot 重启时自动保留排队中与运行中的任务（含参考图、已生成进度和 LLM 唤醒上下文），重新加载后自动继续完成。
            </p>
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
            <v-text-field
              v-model.number="
                config.generation_task_history.resume_task_max_age_minutes
              "
              :disabled="
                !config.generation_task_history.resume_tasks_on_reload
              "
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
            <div class="eyebrow-label">Persistence</div>
            <h2 class="section-title">任务历史与图片持久化</h2>
            <p class="section-subtitle">
              配置任务历史记录与生成图片的本地保留策略（与 AstrBot 插件面板设置双向同步）。
            </p>
          </div>
        </div>

        <div class="switch-grid">
          <div class="setting-switch-card">
            <div class="setting-switch-card__text">
              <div class="setting-switch-card__title">持久化生图任务历史</div>
              <div class="setting-switch-card__desc">
                关闭后保留已有历史，停止新增历史记录；未结算额度另存最小恢复记录。
              </div>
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
              <div class="setting-switch-card__title">持久化生成的图片</div>
              <div class="setting-switch-card__desc">
                开启后写入插件数据目录 generated_images，不会随临时目录清理。
              </div>
            </div>
            <v-switch
              v-model="
                config.generation_task_history.persist_generated_images
              "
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
            <v-text-field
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
            <v-text-field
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
            <v-text-field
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
import CommandOverview from "./CommandOverview.vue";
import { computed } from "vue";
import { ASPECT_RATIOS as ASPECT_RATIO_OPTIONS, RESOLUTIONS as RESOLUTION_OPTIONS } from "../../utils";
import ConfigField from "./ConfigField.vue";

const RESULT_INFO_OPTIONS = ["耗时", "模型", "生成数量", "用量", "任务ID"];
const LLM_TOOL_OPTIONS = ["生图工具", "预设查询工具", "生图任务工具", "预设编辑工具"];
const START_PLACEHOLDERS = [
  "{task_id}",
  "{model}",
  "{mode}",
  "{image_count_block}",
  "{reference_images_block}",
  "{preset_block}",
  "{persona_block}",
  "{aspect_ratio}",
  "{resolution}",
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

function toggleListItem(targetObj, key, item) {
  const list = Array.isArray(targetObj[key]) ? [...targetObj[key]] : [];
  const idx = list.indexOf(item);
  if (idx >= 0) {
    list.splice(idx, 1);
  } else {
    list.push(item);
  }
  targetObj[key] = list;
}

function normalizeUmoList(raw) {
  return (Array.isArray(raw) ? raw : [])
    .map((item) =>
      typeof item === "string"
        ? item.trim()
        : String(item?.value || "").trim(),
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

const nonRetryableCodesModel = computed({
  get: () =>
    (props.config.generation_runtime.non_retryable_status_codes || []).map(
      String,
    ),
  set: (val) => {
    props.config.generation_runtime.non_retryable_status_codes = (
      Array.isArray(val) ? val : []
    )
      .map((item) => Number.parseInt(String(item), 10))
      .filter((num) => Number.isFinite(num) && num >= 100);
  },
});

function insertPlaceholder(placeholder) {
  const current = String(
    props.config.generation.start_task_message_template || "",
  );
  props.config.generation.start_task_message_template = `${current}${placeholder}`;
}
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

.toggle-pill-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.toggle-pill {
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

.toggle-pill:hover {
  border-color: rgb(var(--v-theme-primary));
  color: var(--stats-text);
}

.toggle-pill--active {
  border-color: rgb(var(--v-theme-primary));
  background: var(--stats-soft);
  color: rgb(var(--v-theme-primary));
}

.placeholder-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.ph-chip {
  padding: 5px 11px;
  border-radius: 8px;
  border: 1px solid var(--stats-border-strong);
  background: var(--stats-surface);
  color: rgb(var(--v-theme-primary));
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color 0.14s ease,
    border-color 0.14s ease;
}

.ph-chip:hover {
  background: var(--stats-soft);
  border-color: rgb(var(--v-theme-primary));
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
