// Copies the canonical fee-rules JSON Schema into the web app so the admin editor can validate
// drafts in the browser. `--check` fails if the committed copy is stale (run in CI).
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, "../../../packages/fee-rules/fee_rules.schema.json");
const dst = resolve(here, "../src/generated/fee_rules.schema.json");
const want = readFileSync(src, "utf8");
if (process.argv.includes("--check")) {
  let have = "";
  try {
    have = readFileSync(dst, "utf8");
  } catch {}
  if (have !== want) {
    console.error("src/generated/fee_rules.schema.json is stale: run `npm run sync-schema`");
    process.exit(1);
  }
} else {
  writeFileSync(dst, want);
}
