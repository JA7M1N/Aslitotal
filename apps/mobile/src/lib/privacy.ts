import { authFetch } from '@/lib/api';
import { getApiBaseUrl, getWebBaseUrl } from '@/lib/config';
import type { ConsentPurpose } from '@/lib/consent';

export type ConsentText = {
  purpose: ConsentPurpose;
  version: string;
  title: string;
  body_md: string;
};
export type ConsentState = {
  purpose: ConsentPurpose;
  version: string;
  granted: boolean;
  ts: string;
};
export type ExportState = {
  export_id: string | null;
  status: 'none' | 'queued' | 'running' | 'done' | 'failed';
  download_url?: string | null;
  expires_at?: string | null;
};
export type DeleteResult = { deleted: boolean; message: string; final_removal_by: string };
export type PrivacyInfo = {
  grievance_officer: { email: string; response_days: number };
  retention_days: Record<string, number>;
};

async function call<T>(path: string, init: RequestInit = {}, auth = true): Promise<T> {
  const req = new Request(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init.headers ?? {}) },
  });
  const res = auth ? await authFetch(req) : await fetch(req);
  const body = (await res.json().catch(() => ({}))) as T & { error?: { message?: string } };
  if (!res.ok) throw new Error(body.error?.message ?? `HTTP ${res.status}`);
  return body;
}

export const privacyApi = {
  texts: () => call<ConsentText[]>('/v1/consents/texts', {}, false),
  mine: () => call<ConsentState[]>('/v1/me/consents'),
  record: (purpose: ConsentPurpose, version: string, granted: boolean) =>
    call<ConsentState>('/v1/consents', {
      method: 'POST',
      body: JSON.stringify({ purpose, version, granted }),
    }),
  requestExport: () => call<ExportState>('/v1/me/export', { method: 'POST' }),
  exportStatus: () => call<ExportState>('/v1/me/export'),
  deleteAccount: () => call<DeleteResult>('/v1/me', { method: 'DELETE' }),
  info: () => call<PrivacyInfo>('/v1/privacy', {}, false),
};
export type PrivacyApi = typeof privacyApi;

export const LEGAL_PAGES = ['privacy', 'terms', 'disclosures'] as const;
export type LegalPage = (typeof LEGAL_PAGES)[number];

export function legalUrl(page: LegalPage): string {
  return `${getWebBaseUrl()}/${page}`;
}

export const DEFAULT_GRIEVANCE_EMAIL = 'grievance@aslitotal.example';
