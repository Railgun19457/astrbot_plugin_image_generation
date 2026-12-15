import { test } from "node:test";
import assert from "node:assert/strict";
import {
  examples,
  preview,
  portable,
} from "../frontend/src/providerTemplates.js";

for (const [name, provider] of Object.entries(examples)) {
  test(name, () => {
    const parsed = preview(JSON.stringify({ template_version: 1, provider }));
    assert.equal(parsed.name, "provider_a");
    const out = portable({
      ...provider,
      api_keys: ["fixture-secret"],
      proxy: "fixture-secret",
      headers_json: '{"X-Key":"fixture-secret"}',
      model_profiles: { a: { description: "fixture-secret" } },
      payload_json:
        '{"prompt":"{prompt}","private":{"token":"fixture-secret"}}',
      base_url: "https://api.example.com?token=fixture-secret",
      poll_json: '{"headers":{"Cookie":"fixture-secret"}}',
    });
    assert.ok(!out.includes("fixture-secret"));
    assert.equal(preview(out).__template_key, provider.__template_key);
  });
}
test("reject invalid imports", () => {
  const provider = examples["同步 JSON"];
  for (const patch of [
    { api_keys: ["x"] },
    { request_mode: "async" },
    { poll_json: "[" },
    { base_url: "file:///x" },
    { base_url: "https://api.example.com?token=x" },
  ]) {
    assert.throws(() =>
      preview(
        JSON.stringify({
          template_version: 1,
          provider: { ...provider, ...patch },
        }),
      ),
    );
  }
  assert.throws(() =>
    preview(JSON.stringify({ template_version: 2, provider })),
  );
  assert.throws(() => preview('{"constructor":{}}'));
});
