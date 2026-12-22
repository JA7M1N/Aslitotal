/**
 * Analytics wrapper. Prompt 16 plugs in the real sink (PostHog, consent-gated). Until then
 * events go to registered listeners only (tests, dev logging). Never pass PII or item names.
 */
export type AnalyticsEvent =
  | 'compare_viewed'
  | 'option_expanded'
  | 'deeplink_clicked'
  | 'checklist_copied'
  | 'return_nudge_shown'
  | 'return_nudge_tapped'
  | 'xray_viewed'
  | 'xray_shared'
  | 'shared_text_received';

type Props = Record<string, string | number | boolean | null>;
type Listener = (event: AnalyticsEvent, props: Props) => void;

const listeners = new Set<Listener>();

export function track(event: AnalyticsEvent, props: Props = {}): void {
  listeners.forEach((l) => {
    try {
      l(event, props);
    } catch {
      // analytics must never break the app
    }
  });
}

export function addAnalyticsListener(l: Listener): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}
