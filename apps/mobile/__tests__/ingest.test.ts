import samples from '@/features/ocr/__fixtures__/ocr_samples.json';
import {
  buildIngestPayload,
  recordContributeConsent,
  submitScreenshotText,
} from '@/features/ocr/ingest';
import { containsPii } from '@/features/ocr/redact';

jest.mock('expo-secure-store', () => {
  const store = new Map<string, string>();
  return {
    getItemAsync: jest.fn(async (k: string) => store.get(k) ?? null),
    setItemAsync: jest.fn(async (k: string, v: string) => void store.set(k, v)),
  };
});

type Sample = { lines: string[]; pincode: string };
const allLines = (samples as Sample[]).flatMap((s) => s.lines);
const blocks = allLines.map((text, i) => ({
  text,
  bbox: [0, i * 20, 300, 16] as [number, number, number, number],
}));

function okFetch(body: unknown) {
  return jest.fn(async (_url: string, _init?: RequestInit) => ({
    ok: true,
    status: 200,
    json: async () => body,
  })) as unknown as jest.Mock & typeof fetch;
}

describe('ingest payload', () => {
  it('never contains phone, email, address or foreign pincodes', () => {
    const payload = buildIngestPayload({ blocks, pincode: '560034', capturedAt: new Date(0) });
    const wire = JSON.stringify(payload);
    expect(containsPii(wire)).toBe(false);
    for (const leak of ['Sunshine', 'Priya', 'Sector 45', 'Koramangala', '560095', '700091']) {
      expect(wire).not.toContain(leak);
    }
    expect(payload.image_upload_id).toBeUndefined(); // text only by default
  });

  it('submits the redacted payload with the install id header', async () => {
    const f = okFetch({ verification_id: 'v1' });
    const payload = buildIngestPayload({ blocks, pincode: '560034', capturedAt: new Date(0) });
    await expect(submitScreenshotText(payload, f)).resolves.toBe('v1');
    const [url, init] = f.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/v1\/ingest\/screenshot-text$/);
    const headers = init.headers as Record<string, string>;
    expect(headers['X-Device-Id']).toMatch(/^[0-9a-f]{32}$/);
    expect(containsPii(String(init.body))).toBe(false);
  });

  it('records contribute_prices consent', async () => {
    const f = okFetch({});
    await recordContributeConsent(true, f);
    const [url, init] = f.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/v1\/consents$/);
    expect(JSON.parse(String(init.body))).toEqual({
      purpose: 'contribute_prices',
      version: '2026-12',
      granted: true,
    });
  });

  it('surfaces API error codes', async () => {
    const f = jest.fn(async () => ({
      ok: false,
      status: 403,
      json: async () => ({ error: { code: 'consent_required', message: 'x' } }),
    })) as unknown as typeof fetch;
    const payload = buildIngestPayload({ blocks, pincode: '560034', capturedAt: new Date(0) });
    await expect(submitScreenshotText(payload, f)).rejects.toThrow('consent_required');
  });
});
