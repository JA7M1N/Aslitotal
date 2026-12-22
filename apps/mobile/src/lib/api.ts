/**
 * Typed API client (openapi-fetch + the generated schema in packages/shared-ts).
 * Adds our bearer token, creates an anonymous device session when there is none, and
 * refreshes an expired access token once before giving up.
 */
import createClient from 'openapi-fetch';

import type { components, paths } from '../../../../packages/shared-ts/src/schema';
import { getApiBaseUrl } from './config';
import { getDeviceId } from './device';
import { loadTokens, saveTokens, type Tokens } from './tokens';

export type Schemas = components['schemas'];
export type ProductSummary = Schemas['ProductSummary'];
export type PincodeDetails = Schemas['PincodeDetails'];
export type Membership = Schemas['MembershipItem']['membership'];

export type Health = { status: string; db: boolean; redis: boolean };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export async function fetchHealth(baseUrl: string = getApiBaseUrl()): Promise<Health> {
  const res = await fetch(`${baseUrl}/v1/health`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as Health;
}

type TokenOut = Schemas['TokenOut'];

function toTokens(t: TokenOut): Tokens {
  return {
    access_token: t.access_token,
    refresh_token: t.refresh_token,
    auth_provider: t.auth_provider,
  };
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${getApiBaseUrl()}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = (await res.json().catch(() => ({}))) as {
    error?: { code: string; message: string };
  };
  if (!res.ok) {
    throw new ApiError(res.status, data.error?.code ?? 'http_error', data.error?.message ?? '');
  }
  return data as T;
}

export async function startDeviceSession(): Promise<Tokens> {
  const t = toTokens(
    await postJson<TokenOut>('/v1/auth/device', { device_id: await getDeviceId() }),
  );
  await saveTokens(t);
  return t;
}

export async function exchangeGoogleToken(idToken: string): Promise<Tokens> {
  const t = toTokens(
    await postJson<TokenOut>('/v1/auth/google', {
      id_token: idToken,
      device_id: await getDeviceId(),
    }),
  );
  await saveTokens(t);
  return t;
}

async function refreshTokens(current: Tokens): Promise<Tokens> {
  try {
    const t = toTokens(
      await postJson<TokenOut>('/v1/auth/refresh', { refresh_token: current.refresh_token }),
    );
    await saveTokens(t);
    return t;
  } catch {
    // Refresh token expired or revoked: an anonymous user can simply start again.
    return startDeviceSession();
  }
}

export async function authFetch(input: Request): Promise<Response> {
  const retry = input.clone();
  let tokens = (await loadTokens()) ?? (await startDeviceSession());
  input.headers.set('Authorization', `Bearer ${tokens.access_token}`);
  const res = await fetch(input);
  if (res.status !== 401) return res;
  tokens = await refreshTokens(tokens);
  retry.headers.set('Authorization', `Bearer ${tokens.access_token}`);
  return fetch(retry);
}

export const api = createClient<paths>({
  baseUrl: getApiBaseUrl(),
  fetch: authFetch,
});

/** Unwrap an openapi-fetch result or throw ApiError with the server's error code. */
export function unwrap<T>(r: { data?: T; error?: unknown; response: Response }): T {
  if (r.data !== undefined && r.response.ok) return r.data;
  const err = (r.error as { error?: { code?: string; message?: string } } | undefined)?.error;
  throw new ApiError(r.response.status, err?.code ?? 'http_error', err?.message ?? '');
}

export async function searchProducts(q: string, pincode: string | null): Promise<ProductSummary[]> {
  const r = await api.GET('/v1/catalog/search', {
    params: { query: { q, limit: 20, ...(pincode ? { pincode } : {}) } },
  });
  return unwrap(r).results;
}

export async function resolveLocation(
  lat: number,
  lng: number,
): Promise<{ pincode: string; city: string }> {
  const r = await api.GET('/v1/location/resolve', { params: { query: { lat, lng } } });
  return unwrap(r);
}

export async function getPincode(pincode: string): Promise<PincodeDetails> {
  const r = await api.GET('/v1/location/pincodes/{pincode}', { params: { path: { pincode } } });
  return unwrap(r);
}

export async function saveMemberships(memberships: Membership[]): Promise<void> {
  const r = await api.PUT('/v1/me/memberships', {
    body: { memberships: memberships.map((m) => ({ membership: m, active: true })) },
  });
  unwrap(r);
}
