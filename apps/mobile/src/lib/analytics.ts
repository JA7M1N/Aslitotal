/**
 * The single analytics entry point for the app: `track(event, props)`.
 *
 * - Nothing leaves the device unless the user turned on the `analytics` consent (Profile).
 * - Props go through an allow-list: pincode is allowed; coordinates, names, emails and item
 *   text are not. Event names and props are documented in docs/analytics-events.md.
 * - Events go to PostHog's capture API with a random analytics-only id. Registered listeners
 *   (dev logging, tests) see the sanitised event on the device either way.
 */
import { getPosthog } from '@/lib/config';
import { useSettings } from '@/state/settings';

export type AnalyticsEvent =
  // Product funnel (docs/analytics-events.md)
  | 'onboarding_completed'
  | 'search_performed'
  | 'item_added'
  | 'compare_viewed'
  | 'split_shown'
  | 'deeplink_clicked'
  | 'verification_submitted'
  | 'xray_completed'
  | 'alert_created'
  | 'report_viewed'
  | 'share_card_created'
  // UI detail
  | 'option_expanded'
  | 'checklist_copied'
  | 'return_nudge_shown'
  | 'return_nudge_tapped'
  | 'xray_viewed'
  | 'xray_shared'
  | 'shared_text_received';

type Value = string | number | boolean | null;
type Props = Record<string, Value>;
type Listener = (event: AnalyticsEvent, props: Props) => void;

const ALLOWED_PROPS = new Set([
  'pincode',
  'platform',
  'platforms',
  'kind',
  'rank',
  'options',
  'has_split',
  'item_count',
  'result_count',
  'query_length',
  'qty',
  'status',
  'fees',
  'with_items',
  'matched',
  'source',
  'months',
  'card',
  'target',
  'savings_paise',
  'members',
  'with_quote',
]);
const PINCODE = /^[1-9][0-9]{5}$/;

export function sanitize(props: Props = {}): Props {
  const out: Props = {};
  for (const [k, v] of Object.entries(props)) {
    if (!ALLOWED_PROPS.has(k) || v === undefined) continue;
    if (k === 'pincode' && (typeof v !== 'string' || !PINCODE.test(v))) continue;
    if (typeof v === 'string' && v.length > 64) continue; // free text never belongs here
    out[k] = v;
  }
  return out;
}

const listeners = new Set<Listener>();
type Send = (url: string, body: string) => Promise<unknown>;
let send: Send = (url, body) =>
  fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });

/** Returns true when the event was handed to PostHog. Never throws. */
export function track(event: AnalyticsEvent, props: Props = {}): boolean {
  const clean = sanitize(props);
  listeners.forEach((l) => {
    try {
      l(event, clean);
    } catch {
      // analytics must never break the app
    }
  });
  const { analyticsConsent, analyticsId } = useSettings.getState();
  if (!analyticsConsent || !analyticsId) return false;
  const { key, host } = getPosthog();
  if (!key) return false;
  const body = JSON.stringify({
    api_key: key,
    event,
    distinct_id: analyticsId,
    properties: { ...clean, $lib: 'aslitotal-mobile', $ip: null, $process_person_profile: false },
    timestamp: new Date().toISOString(),
  });
  send(`${host.replace(/\/$/, '')}/i/v0/e/`, body).catch(() => undefined);
  return true;
}

export function addAnalyticsListener(l: Listener): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}

/** Tests only. */
export function __setSender(s: Send): void {
  send = s;
}
