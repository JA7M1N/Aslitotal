#!/usr/bin/env node
/**
 * Dark-pattern lint (heuristic). Part of the CCPA 2023 self-audit, see
 * docs/compliance/dark-pattern-self-audit.md.
 *
 * Fails on two patterns that are easy to spot in code:
 *   1. False urgency: countdown timers and "hurry / only N left / ends in" copy.
 *   2. Basket sneaking: paid add-ons (tips, donations, insurance, memberships, protection plans)
 *      that start selected.
 *   3. Disguised ads: an <a> to an affiliate URL without rel="sponsored" (use AffiliateLink).
 *
 * It is a grep, not a proof: it can miss things and can flag harmless code. To accept a flagged
 * line, add a trailing comment `dark-pattern-ok: <reason>` on that line; reviewers check these.
 *
 * Usage: node scripts/check-dark-patterns.mjs [dir ...]   (default: apps/mobile/src apps/web/src)
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";

const ROOT = new URL("..", import.meta.url).pathname;
const DIRS = process.argv.slice(2).length ? process.argv.slice(2) : ["apps/mobile/src", "apps/web/src"];
const EXT = /\.(tsx?|jsx?|json)$/;
const SKIP = /(__tests__|\.test\.|\.spec\.|node_modules|generated|\.next)/;

const URGENCY = [
  /\bcount\s*-?down\b/i,
  /\bhurry\b/i,
  /\bonly\s+\{?\{?\s*\w*\s*\}?\}?\s*\d*\s*left\b/i,
  /\b(offer|deal|price|sale)\s+ends\s+in\b/i,
  /\b(seconds|minutes|time)\s*(left|remaining)\b/i,
  /\b(secondsLeft|timeLeft|timeRemaining|remainingSeconds)\b/,
];
const PAID_ADDON = /(tip|donat|insurance|protect|add-?on|membership|subscri|warranty)/i;
const PRECHECKED = [
  /\bdefaultChecked\b(?!\s*=\s*\{\s*false\s*\})/,
  /\b(checked|value|selected|isChecked)\s*=\s*\{\s*true\s*\}/,
  /useState\(\s*true\s*\)/,
];

function files(dir) {
  const out = [];
  let entries = [];
  try {
    entries = readdirSync(dir);
  } catch {
    return out;
  }
  for (const f of entries) {
    const p = join(dir, f);
    if (SKIP.test(p)) continue;
    if (statSync(p).isDirectory()) out.push(...files(p));
    else if (EXT.test(p)) out.push(p);
  }
  return out;
}

const problems = [];
for (const d of DIRS) {
  for (const file of files(resolve(ROOT, d))) {
    const lines = readFileSync(file, "utf8").split("\n");
    lines.forEach((line, i) => {
      if (line.includes("dark-pattern-ok:")) return;
      const where = `${relative(ROOT, file)}:${i + 1}`;
      for (const re of URGENCY) {
        if (re.test(line)) problems.push(`${where}  false urgency (${re}): ${line.trim()}`);
      }
      if (/<a\s/.test(line) && /(affiliate|linksredirect|earnkaro|cuelinks)/i.test(line) && !/rel=[^>]*sponsored/.test(line)) {
        problems.push(`${where}  affiliate link without rel="sponsored": ${line.trim()}`);
      }
      if (!file.endsWith(".json")) {
        const near = lines.slice(Math.max(0, i - 3), i + 4).join("\n");
        for (const re of PRECHECKED) {
          if (re.test(line) && PAID_ADDON.test(near)) {
            problems.push(`${where}  pre-selected paid add-on (${re}): ${line.trim()}`);
          }
        }
      }
    });
  }
}

if (problems.length) {
  console.error("Dark-pattern check failed (heuristic; see docs/compliance/dark-pattern-self-audit.md):");
  for (const p of problems) console.error("  " + p);
  process.exit(1);
}
console.log(`Dark-pattern check passed (${DIRS.join(", ")}).`);
