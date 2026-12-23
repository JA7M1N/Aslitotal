import { authFetch } from '@/lib/api';
import { getApiBaseUrl } from '@/lib/config';

export type LaunchConfig = { cities: string[] };
export type WaitlistResult = { pincode: string; city: string | null; joined: boolean };

/** Cities where price comparison is live. Public, no sign-in. */
export async function fetchLaunchConfig(): Promise<LaunchConfig> {
  const res = await fetch(`${getApiBaseUrl()}/v1/launch`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as LaunchConfig;
}

export function isCityLive(city: string | null, cfg: LaunchConfig | undefined): boolean {
  // Until the config loads (or if it fails), do not block the user.
  if (!cfg) return true;
  if (!city) return false;
  return cfg.cities.some((c) => c.toLowerCase() === city.toLowerCase());
}

export async function joinWaitlist(pincode: string): Promise<WaitlistResult> {
  const res = await authFetch(
    new Request(`${getApiBaseUrl()}/v1/waitlist`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pincode }),
    }),
  );
  const body = (await res.json().catch(() => ({}))) as WaitlistResult & {
    error?: { message?: string };
  };
  if (!res.ok) throw new Error(body.error?.message ?? `HTTP ${res.status}`);
  return body;
}
