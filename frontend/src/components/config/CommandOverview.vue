<template>
  <section class="stat-card panel-card">
    <div class="card-head compact">
      <div>
        <div class="eyebrow-label">Shortcuts</div>
        <h2 class="section-title">快捷指令一览</h2>
        <p class="section-subtitle">
          按当前配置草稿和已保存模板检查。与其他插件的冲突会在保存时检查。
        </p>
      </div>
      <v-chip v-if="issues" color="warning">{{ issues }} 项需处理</v-chip>
    </div>
    <v-text-field
      v-model="search"
      label="查找指令、模型或模板"
      variant="outlined"
      density="comfortable"
      clearable
      hide-details
    />
    <v-table v-if="filtered.length" density="comfortable">
      <thead>
        <tr>
          <th>指令</th>
          <th>来源</th>
          <th>目标</th>
          <th>检查结果</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(row, index) in filtered" :key="index">
          <td>/{{ row.name }}</td>
          <td>{{ row.source }}</td>
          <td>{{ row.target }}</td>
          <td :class="{ 'text-warning': row.issue }">
            {{ row.issue || "可用" }}
          </td>
        </tr>
      </tbody>
    </v-table>
    <p v-else class="section-subtitle mt-4">
      {{ search ? "没有匹配的指令" : "暂未配置快捷指令" }}
    </p>
  </section>
</template>
<script setup>
import { computed, ref } from "vue";
import { commandRows } from "./commands.mjs";
const props = defineProps({ config: Object });
const search = ref("");
const rows = computed(() => commandRows(props.config));
const issues = computed(() => rows.value.filter((row) => row.issue).length);
const filtered = computed(() =>
  rows.value.filter((row) =>
    ("/" + row.key + " " + row.source + " " + row.target)
      .toLowerCase()
      .includes(search.value?.trim().toLowerCase() || ""),
  ),
);
</script>
