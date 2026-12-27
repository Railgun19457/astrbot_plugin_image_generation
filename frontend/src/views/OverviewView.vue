<template>
  <div>
    <div class="section-toolbar">
      <div>
        <h2 class="section-title">{{ t("overview.statsTitle", "使用统计") }}</h2>
        <div class="section-subtitle">{{ rangeCaption }}</div>
      </div>
      <div class="range-switch" role="group">
        <button
          v-for="option in dayOptions"
          :key="option.value"
          type="button"
          class="range-chip"
          :class="{ active: days === option.value }"
          :disabled="loading"
          @click="selectDays(option.value)"
        >
          {{ option.title }}
        </button>
      </div>
    </div>

    <div class="overview-grid">
      <StatCard
        :label="t('overview.totalTasks', '总任务')"
        :value="summary.total_tasks ?? '--'"
        :meta="avgDurationText"
        icon="$images"
      />
      <StatCard
        :label="t('overview.successRate', '成功率')"
        :value="`${summary.success_rate ?? 0}%`"
        :meta="successMeta"
        icon="$success"
      />
      <StatCard
        :label="t('overview.totalImages', '生成图片')"
        :value="summary.total_images ?? '--'"
        :meta="imageMeta"
        icon="$image"
      />
      <StatCard
        :label="t('overview.uniqueUsers', '用户数')"
        :value="summary.unique_users ?? '--'"
        :meta="modelMeta"
        icon="$users"
      />
    </div>

    <section class="stat-card panel-card trend-panel">
      <div class="card-head">
        <div>
          <div class="section-title">
            {{ t("overview.dailyTrend", "每日任务量") }}
          </div>
          <div class="section-subtitle">{{ trendCaption }}</div>
        </div>
        <div class="section-metric">
          <span class="metric-label">{{ t("overview.totalTasks", "总任务") }}</span>
          <span class="metric-value">{{ trendTotal }}</span>
        </div>
      </div>

      <div v-if="loading && !stats" class="loading-wrap">
        <v-progress-circular indeterminate color="grey-darken-1" />
      </div>
      <TrendLineChart
        v-else
        :points="stats?.trend || []"
        :height="248"
        :value-label="t('overview.totalTasks', '总任务')"
        :empty-text="t('overview.noData', '暂无统计数据')"
      />
    </section>

    <div class="panel-grid panel-grid--equal">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div class="section-title">
            {{ t("overview.statusChart", "任务状态") }}
          </div>
        </div>
        <DonutChart
          :items="statusItems"
          :total-label="t('overview.totalTasks', '总任务')"
          :empty-text="t('overview.noData', '暂无统计数据')"
        />
      </section>

      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div class="section-title">
            {{ t("overview.sourceChart", "任务来源") }}
          </div>
        </div>
        <DonutChart
          :items="stats?.source_distribution || []"
          :total-label="t('overview.totalTasks', '总任务')"
          :empty-text="t('overview.noData', '暂无统计数据')"
        />
      </section>
    </div>

    <div class="panel-grid panel-grid--equal">
      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div class="section-title">
            {{ t("overview.modelChart", "模型使用") }}
          </div>
        </div>
        <RankingList
          :items="modelItems"
          :empty-text="t('overview.noData', '暂无统计数据')"
        />
      </section>

      <section class="stat-card panel-card">
        <div class="card-head compact">
          <div class="section-title">
            {{ t("overview.userChart", "活跃用户") }}
          </div>
        </div>
        <RankingList
          :items="userItems"
          :empty-text="t('overview.noData', '暂无统计数据')"
        />
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from "vue";
import { apiGet } from "../api";
import { t } from "../i18n";
import { formatDuration, statusLabel } from "../utils";
import StatCard from "../components/StatCard.vue";
import RankingList from "../components/RankingList.vue";
import TrendLineChart from "../components/TrendLineChart.vue";
import DonutChart from "../components/DonutChart.vue";

const STATUS_CHART_COLORS = {
  queued: "#8466ca",
  pending: "#499cae",
  running: "#3286d5",
  cancelling: "#d6942d",
  succeeded: "#139c87",
  failed: "#db6d64",
  cancelled: "#78879e",
};

const props = defineProps({
  refreshKey: { type: Number, default: 0 },
});

const days = ref(7);
const stats = ref(null);
const loading = ref(false);

const dayOptions = computed(() => [
  { title: t("gallery.days1", "近 1 天"), value: 1 },
  { title: t("gallery.days7", "近 7 天"), value: 7 },
  { title: t("gallery.days30", "近 30 天"), value: 30 },
  { title: t("gallery.daysAll", "全部时间"), value: 0 },
]);

const summary = computed(() => stats.value?.summary || {});
const trendTotal = computed(() =>
  (stats.value?.trend || []).reduce((sum, point) => sum + (point.count || 0), 0),
);

const rangeCaption = computed(() => {
  const current = dayOptions.value.find((item) => item.value === days.value);
  return t("overview.rangeCaption", "{range} · 共 {total} 个任务", {
    range: current?.title || "",
    total: summary.value.total_tasks ?? 0,
  });
});

const trendCaption = computed(() =>
  t("overview.trendCaption", "{granularity} · 区间内 {total} 个任务", {
    granularity:
      stats.value?.trend_granularity === "hour"
        ? t("overview.granularityHour", "按小时")
        : t("overview.granularityDay", "按天"),
    total: trendTotal.value,
  }),
);

const avgDurationText = computed(() =>
  summary.value.avg_duration_seconds
    ? t("overview.avgDuration", "平均耗时 {duration}", {
        duration: formatDuration(summary.value.avg_duration_seconds),
      })
    : "",
);

const successMeta = computed(() =>
  t("overview.successMeta", "成功 {success} / 终态 {terminal}", {
    success: summary.value.success_tasks ?? 0,
    terminal:
      (summary.value.success_tasks ?? 0) +
      (summary.value.failed_tasks ?? 0) +
      (summary.value.cancelled_tasks ?? 0),
  }),
);

const imageMeta = computed(() =>
  t("overview.imageMeta", "可用 {available}", {
    available: summary.value.available_images ?? 0,
  }),
);

const modelMeta = computed(() =>
  t("overview.modelMeta", "模型 {models}", {
    models: summary.value.unique_models ?? 0,
  }),
);

const formatRankingMeta = (item) => {
  const parts = [
    t("overview.modelSuccessRate", "成功率 {rate}%", {
      rate: item.success_rate ?? 0,
    }),
  ];
  if (typeof item.image_count === "number") {
    parts.push(`出图 ${item.image_count} 张`);
  }
  return parts.join(" · ");
};

const modelItems = computed(() =>
  (stats.value?.model_distribution || []).map((item) => ({
    name: item.name,
    count: item.count,
    meta: formatRankingMeta(item),
  })),
);

const userItems = computed(() =>
  (stats.value?.user_distribution || []).map((item) => ({
    name: item.name,
    count: item.count,
    meta: formatRankingMeta(item),
  })),
);

const statusItems = computed(() =>
  (stats.value?.status_distribution || []).map((item) => ({
    name: statusLabel(item.name),
    count: item.count,
    color: STATUS_CHART_COLORS[item.name] || STATUS_CHART_COLORS.cancelled,
  })),
);

function selectDays(nextDays) {
  if (days.value === nextDays) {
    return;
  }
  days.value = nextDays;
  load();
}

async function load() {
  loading.value = true;
  try {
    stats.value = await apiGet("page/stats", { days: days.value });
  } catch {
    stats.value = null;
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.refreshKey,
  () => load(),
);

onMounted(load);
</script>

<style scoped>
.trend-panel {
  margin-bottom: 20px;
}
</style>
