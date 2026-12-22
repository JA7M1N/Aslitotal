/** Client for /v1/ingest: text-only upload by default; the image only on explicit opt-in. */
import { track } from '@/lib/analytics';
import { getApiBaseUrl } from '@/lib/config';
import { getDeviceId } from '@/lib/device';
import { authFetch } from '@/lib/api';

import { redactBlocks } from './redact';
import type { OcrBlock, PlatformId } from './types';

export const CONSENT_VERSION = '2026-12';

export type IngestPayload = {
  platform_hint?: PlatformId;
  captured_at: string;
  pincode: string;
  blocks: OcrBlock[];
  image_upload_id?: string;
  quote_id?: string;
};

type Fetch = typeof globalThis.fetch;

/**
 * API calls carry the session token (refreshed on 401), so a signed-in user's upload and the
 * later X-ray lookup resolve to the same account. Never used for the presigned image PUT.
 */
const apiFetch: Fetch = (input, init) =>
  authFetch(new Request(input instanceof Request ? input : String(input), init));

/** Builds the upload body. Redaction runs here too, so unredacted text can never be sent. */
export function buildIngestPayload(input: {
  blocks: readonly OcrBlock[];
  pincode: string;
  capturedAt: Date;
  platformHint?: PlatformId;
  imageUploadId?: string;
  quoteId?: string;
}): IngestPayload {
  const payload: IngestPayload = {
    captured_at: input.capturedAt.toISOString(),
    pincode: input.pincode,
    blocks: redactBlocks(input.blocks, input.pincode),
  };
  if (input.platformHint) payload.platform_hint = input.platformHint;
  if (input.imageUploadId) payload.image_upload_id = input.imageUploadId;
  if (input.quoteId) payload.quote_id = input.quoteId;
  return payload;
}

async function call<T>(path: string, init: RequestInit, f: Fetch): Promise<T> {
  const res = await f(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      'X-Device-Id': await getDeviceId(),
      ...(init.headers ?? {}),
    },
  });
  const body = (await res.json()) as T & { error?: { code: string; message: string } };
  if (!res.ok) throw new Error(body.error?.code ?? `HTTP ${res.status}`);
  return body;
}

export async function recordContributeConsent(
  granted: boolean,
  f: Fetch = apiFetch,
): Promise<void> {
  await call(
    '/v1/consents',
    {
      method: 'POST',
      body: JSON.stringify({ purpose: 'contribute_prices', version: CONSENT_VERSION, granted }),
    },
    f,
  );
}

export async function hasContributeConsent(f: Fetch = apiFetch): Promise<boolean> {
  const rows = await call<{ purpose: string; granted: boolean }[]>(
    '/v1/consents',
    { method: 'GET' },
    f,
  );
  return rows.some((r) => r.purpose === 'contribute_prices' && r.granted);
}

/** Only called when the user taps "Send image to improve accuracy". */
export async function uploadScreenshot(
  imageUri: string,
  f: Fetch = apiFetch,
  raw: Fetch = globalThis.fetch,
): Promise<string> {
  const slot = await call<{ upload_id: string; url: string; headers: Record<string, string> }>(
    '/v1/ingest/image-upload-url',
    { method: 'POST' },
    f,
  );
  const image = await raw(imageUri);
  const put = await raw(slot.url, {
    method: 'PUT',
    headers: slot.headers,
    body: await image.blob(),
  });
  if (!put.ok) throw new Error(`upload failed: HTTP ${put.status}`);
  return slot.upload_id;
}

export async function submitScreenshotText(
  payload: IngestPayload,
  f: Fetch = apiFetch,
): Promise<string> {
  const out = await call<{ verification_id: string }>(
    '/v1/ingest/screenshot-text',
    { method: 'POST', body: JSON.stringify(payload) },
    f,
  );
  track('verification_submitted', {
    platform: payload.platform_hint ?? null,
    pincode: payload.pincode,
    with_quote: !!payload.quote_id,
  });
  return out.verification_id;
}
