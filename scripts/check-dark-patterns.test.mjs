import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { test } from "node:test";

const script = new URL("./check-dark-patterns.mjs", import.meta.url).pathname;
const run = (...dirs) => spawnSync(process.execPath, [script, ...dirs], { encoding: "utf8" });

test("flags countdowns, urgency copy and pre-selected paid add-ons", () => {
  const r = run(new URL("./fixtures/dark-patterns", import.meta.url).pathname);
  assert.equal(r.status, 1);
  for (const kind of ["pre-selected paid add-on", "false urgency"]) assert.match(r.stderr, new RegExp(kind));
  assert.match(r.stderr, /bad\.tsx:1 /);
  assert.match(r.stderr, /bad\.tsx:4 /);
  assert.match(r.stderr, /affiliate link without rel/);
});

test("the app and web sources pass", () => {
  const r = run();
  assert.equal(r.status, 0, r.stderr);
});
