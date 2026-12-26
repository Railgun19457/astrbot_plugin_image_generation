import test from "node:test";
import assert from "node:assert/strict";
import { review } from "../frontend/src/components/config/merge.mjs";
test("merge independent changes and require a choice on the same setting", () => {
  const args = [
    { a: 0, b: 0, c: 0 },
    { a: 1, b: 0, c: 1 },
    { a: 0, b: 1, c: 2 },
  ];
  const { rows, result } = review(...args);
  assert.deepEqual(result, { a: 1, b: 1, c: 2 });
  assert.equal(rows.length, 1);
  assert.equal(review(...args, { [rows[0].code]: "mine" }).result.c, 1);
});
test("provider values are not exposed and ordered lists remain atomic when renamed", () => {
  const cfg = (name, k) => ({ api_providers: [{ name, api_keys: [k] }] });
  const { rows } = review(
    cfg("a", "secret1"),
    cfg("a", "secret2"),
    cfg("a", "secret3"),
  );
  assert.equal(rows.length, 1);
  assert.ok(!JSON.stringify(rows).includes("secret"));
  assert.equal(
    review(cfg("a", "x"), cfg("b", "x"), cfg("a", "y")).rows[0].label,
    "api_providers",
  );
});
test("template conflict keeps separate edits to the same named row", () => {
  const cfg = (prompt, model) => ({
    personas: [{ name: "foo", prompt, model }],
  });
  assert.deepEqual(
    review(cfg("a", "a"), cfg("b", "a"), cfg("a", "b")).result,
    cfg("b", "b"),
  );
});
