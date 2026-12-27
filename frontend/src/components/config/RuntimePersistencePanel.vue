<template>
  <div class="cfg-stack">
    <!-- Runtime Control -->
    <template v-if="section === 'runtime'">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <h2 class="section-title">运行控制</h2>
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

    <!-- Persistence & Reload Resume -->
    <template v-else>
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <h2 class="section-title">
            插件重载后继续任务
            <HelpTip
              text="重启后继续排队和运行中的任务，保留参考图、生成进度和唤醒上下文。"
            />
          </h2>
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
          <h2 class="section-title">任务历史与图片持久化</h2>
        </div>

        <div class="switch-grid">
          <div class="setting-switch-card">
            <div class="setting-switch-card__text">
              <div class="setting-switch-card__title">
                持久化生图任务历史
                <HelpTip text="关闭后保留已有历史，未结算额度另存恢复记录。" />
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
import ConfigField from "./ConfigField.vue";

defineProps({
  section: { type: String, required: true },
  config: { type: Object, required: true },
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
</style>
