"use client";

/**
 * The single analytics entry point for the web app. Mirrors apps/mobile/src/lib/analytics.ts:
 * nothing is sent unless the visitor granted the `analytics` consent, and props are filtered to
 * an allow-list so no PII (coordinates, names, item text, emails) can leak into PostHog.
 * Event names and props are documented in docs/analytics-events.md.
 */
import type { PostHog } from "posthog-js";

export const EVENTS = [
  "onboarding_completed",
  "search_performed",
  "item_added",
  "compare_viewed",
  "split_shown",
  "deeplink_clicked",
  "verification_submitted",
  "xray_completed",
  "alert_created",
  "report_viewed",
  "share_card_created",
  "admin_rule_published",
] as const;
export type AnalyticsEvent = (typeof EVENTS)[number];

/** Props that may be sent. Anything else is dropped. */
const ALLOWED_PROPS = new Set([
  "pincode",
  "platform",
  "platforms",
  "kind",
  "item_count",
  "result_count",
  "rank",
  "savings_paise",
  "total_paise",
  "confidence",
  "source",
  "status",
  "month",
  "role",
]);
const PINCODE = /^[1-9][0-9]{5}$/;

export type Props = Record<string, string | number | boolean | string[] | null | undefined>;
const CONSENT_KEY = "asli.consent.analytics";

export function sanitize(props: Props = {}): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(props)) {
    if (!ALLOWED_PROPS.has(k) || v === undefined) continue;
    if (k === "pincode" && (typeof v !== "string" || !PINCODE.test(v))) continue;
    out[k] = v;
  }
  return out;
}

type Sink = Pick<PostHog, "capture" | "opt_out_capturing">;
let sink: Sink | null = null;
let loading: Promise<Sink | null> | null = null;

export function hasConsent(): boolean {
  return typeof window !== "undefined" && window.localStorage.getItem(CONSENT_KEY) === "granted";
}

export function setConsent(granted: boolean): void {
  window.localStorage.setItem(CONSENT_KEY, granted ? "granted" : "denied");
  if (!granted) sink?.opt_out_capturing();
}

async function load(): Promise<Sink | null> {
  const key = process.env.NEXT_PUBLIC_POSTHOG_KEY;
  if (!key) return null;
  const { default: posthog } = await import("posthog-js");
  posthog.init(key, {
    api_host: process.env.NEXT_PUBLIC_POSTHOG_HOST ?? "https://eu.i.posthog.com",
    autocapture: false,
    capture_pageview: false,
    disable_session_recording: true,
    persistence: "localStorage",
    ip: false,
  } as Parameters<typeof posthog.init>[1]);
  return posthog;
}

/** For tests: inject a sink instead of PostHog. */
export function __setSink(s: Sink | null): void {
  sink = s;
  loading = s ? Promise.resolve(s) : null;
}

export async function track(event: AnalyticsEvent, props?: Props): Promise<boolean> {
  if (!hasConsent()) return false;
  if (!sink) {
    loading ??= load();
    sink = await loading;
  }
  if (!sink) return false;
  sink.capture(event, sanitize(props));
  return true;
}
