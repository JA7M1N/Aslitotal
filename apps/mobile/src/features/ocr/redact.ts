/**
 * On-device PII redaction for OCR text, run BEFORE anything leaves the phone.
 * Mirrors packages/core/asli_core/parsing/redact.py; both are tested against
 * __fixtures__/ocr_samples.json so they cannot drift apart.
 */
import type { OcrBlock } from './types';

const PHONE_RE = /(?<![\dA-Za-z])(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)/g;
const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
// Order / transaction ids: 10+ alphanumerics (dashes allowed) containing at least one digit.
const LONG_ID_RE = /(?<![A-Za-z0-9-])(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{10,}(?![A-Za-z0-9-])/g;
const PINCODE_RE = /(?<![\d₹.,])(?<!rs)(?<!rs\.)(?<!rs\. )[1-9]\d{5}(?![\d.,])/gi;
const ADDRESS_KEY_RE =
  /^\s*(deliver(?:ing)?\s+to|delivery\s+address|address|flat|house|name)\b\s*[:-]?/i;
const MONEY_RE = /(?:₹|\brs\.?)\s*\d/i;
const ADDRESS_FOLLOW_LINES = 2;

export const MASK_PHONE = '[phone]';
export const MASK_EMAIL = '[email]';
export const MASK_ID = '[id]';
export const MASK_ADDRESS = '[address]';

export function redactLine(line: string, pincode: string): string {
  return line
    .replace(EMAIL_RE, MASK_EMAIL)
    .replace(PHONE_RE, MASK_PHONE)
    .replace(PINCODE_RE, pincode)
    .replace(LONG_ID_RE, (m) => (m === pincode ? m : MASK_ID));
}

/** Redact OCR lines in reading order. `pincode` is the user's selected pincode. */
export function redactLines(lines: readonly string[], pincode: string): string[] {
  const out: string[] = [];
  let follow = 0;
  for (const raw of lines) {
    const m = ADDRESS_KEY_RE.exec(raw);
    if (m) {
      out.push(`${m[0].trimEnd()} ${MASK_ADDRESS}`);
      follow = ADDRESS_FOLLOW_LINES;
      continue;
    }
    if (follow > 0 && !MONEY_RE.test(raw)) {
      follow -= 1;
      out.push(MASK_ADDRESS);
      continue;
    }
    follow = 0;
    out.push(redactLine(raw, pincode));
  }
  return out;
}

/** Sort blocks into reading order (top to bottom, then left to right) and redact them. */
export function redactBlocks(blocks: readonly OcrBlock[], pincode: string): OcrBlock[] {
  const ordered = [...blocks].sort((a, b) => a.bbox[1] - b.bbox[1] || a.bbox[0] - b.bbox[0]);
  const texts = redactLines(
    ordered.map((b) => b.text),
    pincode,
  );
  return ordered.map((b, i) => ({ text: texts[i], bbox: b.bbox }));
}

export function containsPii(text: string): boolean {
  return new RegExp(EMAIL_RE.source).test(text) || new RegExp(PHONE_RE.source).test(text);
}
