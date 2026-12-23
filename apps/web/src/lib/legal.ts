import { readFileSync } from "node:fs";
import { join } from "node:path";

import { marked } from "marked";

/** Legal drafts copied from docs/legal by scripts/sync-schema.mjs (server-only, build time). */
export type LegalDoc = "privacy-policy" | "terms" | "disclosures" | "retention";

export function legalMarkdown(doc: LegalDoc): string {
  return readFileSync(join(process.cwd(), "src/generated/legal", `${doc}.md`), "utf8");
}

/** Repo-authored, trusted markdown to HTML. Headings get ids so sections can be linked. */
export function renderLegal(md: string): string {
  const html = marked.parse(md, { async: false, gfm: true });
  return html.replace(/<h([23])>([^<]+)<\/h\1>/g, (_m, level: string, text: string) => {
    const id = text
      .toLowerCase()
      .replace(/^\d+\.\s*/, "")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/(^-|-$)/g, "");
    return `<h${level} id="${id}">${text}</h${level}>`;
  });
}

export const GRIEVANCE_EMAIL = process.env.NEXT_PUBLIC_GRIEVANCE_EMAIL ?? "grievance@aslitotal.example";
