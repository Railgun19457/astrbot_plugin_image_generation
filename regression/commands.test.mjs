import test from "node:test";
import assert from "node:assert/strict";
import { commandRows } from "../frontend/src/components/config/commands.mjs";

test("command conflicts include legacy shortcuts, cache and manual overrides", () => {
  const config = {
    model_routing: { command_aliases: ["Auto", "G", "生图 重试"] },
    api_providers: [
      {
        name: "a",
        available_models: ["x"],
        model_cache: [{ id: "x", capabilities: { shortcut_commands: ["g"] } }],
      },
    ],
    prompt_templates: {
      personas: [{ name: "猫", shortcut_enabled: true }],
      preset_templates: [{ preset_name: "猫" }],
    },
  };
  const issues = () => commandRows(config).map((r) => r.issue);
  assert.deepEqual(issues(), [
    "保留名称",
    "名称重复",
    "格式无效",
    "名称重复",
    "",
  ]);
  config.api_providers[0].model_profiles = { x: { shortcut_commands: [] } };
  config.prompt_templates.shortcuts_enabled = true;
  assert.deepEqual(issues(), [
    "保留名称",
    "",
    "格式无效",
    "名称重复",
    "名称重复",
  ]);
  config.prompt_templates.shortcuts_enabled = false;
  assert.equal(issues().length, 3);
});
