// Copies canonical files from the monorepo into the web app (its Docker build context is
// apps/web only): the fee-rules JSON Schema for the admin editor, and the legal drafts rendered
// at /privacy, /terms and /disclosures. `--check` fails if a committed copy is stale (run in CI).
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const repo = resolve(here, "../../..");
const out = resolve(here, "../src/generated");
const COPIES = [
  ["packages/fee-rules/fee_rules.schema.json", "fee_rules.schema.json"],
  ["docs/legal/privacy-policy.md", "legal/privacy-policy.md"],
  ["docs/legal/terms.md", "legal/terms.md"],
  ["docs/legal/disclosures.md", "legal/disclosures.md"],
  ["docs/retention.md", "legal/retention.md"],
];

let stale = false;
for (const [from, to] of COPIES) {
  const want = readFileSync(resolve(repo, from), "utf8");
  const dst = resolve(out, to);
  if (process.argv.includes("--check")) {
    let have = "";
    try {
      have = readFileSync(dst, "utf8");
    } catch {}
    if (have !== want) {
      console.error(`src/generated/${to} is stale: run \`npm run sync-schema\``);
      stale = true;
    }
  } else {
    mkdirSync(dirname(dst), { recursive: true });
    writeFileSync(dst, want);
  }
}
if (stale) process.exit(1);
