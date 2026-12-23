// PII scrubbing for crash reports; same rules as the API and web (emails, phones masked,
// coordinates rounded to 3 dp, auth headers and tokens redacted, user identity dropped).

const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const PHONE = /(?<![\w+])(?:\+?91[\s-]?|0)?[6-9](?:[\s-]?\d){9}(?!\d)/g;
const COORD_KV = /\b(lat|lng|lon|latitude|longitude)(["']?\s*[:=]\s*["']?)(-?\d{1,3}\.\d{4,})/gi;
const COORD_PAIR = /(-?\d{1,2}\.\d{4,})\s*,\s*(-?\d{1,3}\.\d{4,})/g;
const SECRET_KEYS =
  /^(authorization|cookie|set-cookie|x-api-key|password|token|access_token|refresh_token|otp)$/i;

export function scrubText(text: string): string {
  return text
    .replace(EMAIL, '[email]')
    .replace(
      COORD_KV,
      (_m, k: string, sep: string, v: string) => `${k}${sep}${Number(v).toFixed(3)}`,
    )
    .replace(COORD_PAIR, '[coords]')
    .replace(PHONE, '[phone]');
}

export function scrubValue(value: unknown, depth = 0): unknown {
  if (depth > 8) return '[depth]';
  if (typeof value === 'string') return scrubText(value);
  if (Array.isArray(value)) return value.map((v) => scrubValue(v, depth + 1));
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      out[k] = SECRET_KEYS.test(k) ? '[redacted]' : scrubValue(v, depth + 1);
    }
    return out;
  }
  return value;
}

export function scrubEvent<T extends object>(event: T): T {
  const copy = scrubValue(event) as Record<string, unknown>;
  if (copy.user) copy.user = undefined;
  return copy as T;
}
