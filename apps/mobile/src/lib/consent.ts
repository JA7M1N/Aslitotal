import { authFetch } from '@/lib/api';
import { getApiBaseUrl } from '@/lib/config';

export const CONSENT_VERSION = '2026-12';
export type ConsentPurpose = 'contribute_prices' | 'b2b_aggregate' | 'analytics' | 'marketing';

/** Records a consent decision on the server (append-only; the latest record wins). */
export async function recordConsent(purpose: ConsentPurpose, granted: boolean): Promise<void> {
  const res = await authFetch(
    new Request(`${getApiBaseUrl()}/v1/consents`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ purpose, version: CONSENT_VERSION, granted }),
    }),
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}
