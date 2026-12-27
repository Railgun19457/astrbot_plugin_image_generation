<template>
  <section class="stat-card panel-card">
    <div class="card-head">
      <h2 class="section-title">快捷指令</h2>
      <v-btn color="primary" variant="tonal" @click="add">新增指令</v-btn>
    </div>
    <p class="section-subtitle mb-4">输入别名后按回车，不带 /。生图时可用 [参数] 覆盖默认值。</p>
    <v-defaults-provider :defaults="inputs">
      <v-expansion-panels multiple>
        <v-expansion-panel v-for="(row,i) in config.shortcuts" :key="i">
          <v-expansion-panel-title>
            {{ row.enabled === false ? "已停用 · " : "" }}{{ row.aliases.map(a=>"/"+a).join(" · ") || "新指令" }} → {{ row.target }}
          </v-expansion-panel-title>
          <v-expansion-panel-text>
            <div class="cfg-grid">
              <v-combobox v-model="row.aliases" label="指令别名" multiple chips closable-chips />
              <v-select v-model="row.target" label="目标指令" :items="targets" @update:model-value="reset(row)" />
              <v-text-field v-model="row.description" label="说明" />
              <v-switch v-model="row.enabled" label="启用" color="primary" hide-details />
              <template v-if="row.target==='生图'">
                <v-combobox v-model="row.parameters.model" label="模型或精确渠道" :items="models" clearable />
                <v-select v-model="row.parameters.presets" label="预设" :items="presets" multiple chips />
                <v-select v-model="row.parameters.personas" label="人设" :items="personas" multiple chips />
                <v-text-field v-model.number="row.parameters.count" label="数量" type="number" min="1" />
                <v-text-field v-model="row.parameters.ratio" label="比例" placeholder="16:9" />
                <v-select v-model="row.parameters.resolution" label="分辨率" :items="['1K','1.5K','2K','4K']" clearable />
                <v-text-field v-model="row.parameters.pixels" label="像素尺寸" hint="与比例、分辨率互斥" placeholder="1216x832" />
                <v-textarea v-model="row.parameters.prompt" label="前置提示词" rows="2" />
                <v-switch v-model="row.parameters.edit" label="编辑" hide-details />
                <v-switch v-model="row.parameters.gif" label="GIF" hide-details />
              </template>
              <v-text-field v-else v-model="row.args" label="默认子命令和参数" />
            </div>
            <DeleteButton label="删除快捷指令" confirm="从草稿移除此快捷指令及全部别名？" @remove="config.shortcuts.splice(i,1)" />
          </v-expansion-panel-text>
        </v-expansion-panel>
      </v-expansion-panels>
    </v-defaults-provider>
  </section>
</template>
<script setup>
import DeleteButton from "../common/DeleteButton.vue";
import { shortcutDraft } from "./commands.mjs";
import { computed } from "vue";
const props = defineProps({ config: { type:Object, required:true } });
const targets=["生图","生图模型","生图任务","生图取消","预设"];
const inputs=Object.fromEntries(["VCombobox","VTextarea","VTextField","VSelect"].map(k=>[k,{variant:"outlined",density:"comfortable",hideDetails:"auto"}]));
const models=computed(()=>[...new Set(["自动",...props.config.api_providers.flatMap(p=>(p.available_models||[]).flatMap(id=>[p.model_profiles?.[id]?.logical_id||id,p.name+"/"+id]))])]);
const presets=computed(()=>props.config.prompt_templates.preset_templates.map(p=>p.preset_name));
const personas=computed(()=>props.config.prompt_templates.personas.map(p=>p.persona_name));
function reset(row) {
  row.parameters={};
  row.args="";
}
function add() {
  props.config.shortcuts.unshift(shortcutDraft());
}
</script>
