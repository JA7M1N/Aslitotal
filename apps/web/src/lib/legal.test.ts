import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { renderLegal } from "./legal.ts";

const DRAFT = "DRAFT – requires review by Indian counsel before publication";

test("every legal page is marked as a draft and renders", () => {
  for (const doc of ["privacy-policy", "terms", "disclosures"]) {
    const md = readFileSync(new URL(`../generated/legal/${doc}.md`, import.meta.url), "utf8");
    assert.ok(md.includes(DRAFT), doc);
    const html = renderLegal(md);
    assert.match(html, /<h1/);
    assert.ok(html.includes("Indian counsel"));
  }
});

test("headings get stable ids", () => {
  assert.match(renderLegal("## 5. Your rights\n\ntext"), /<h2 id="your-rights">5\. Your rights<\/h2>/);
});

test("affiliate links are sponsored nofollow", () => {
  const src = readFileSync(new URL("../components/AffiliateLink.tsx", import.meta.url), "utf8");
  assert.match(src, /sponsored nofollow/);
});
