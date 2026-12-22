import type { components } from '../../../../../packages/shared-ts/src/schema';
import { api, unwrap } from '@/lib/api';

export type Xray = components['schemas']['XrayOut'];
export type SharedTextResult = components['schemas']['SharedTextOut'];
export type ProductDetail = components['schemas']['ProductDetail'];

export async function getXray(verificationId: string): Promise<Xray> {
  return unwrap(
    await api.GET('/v1/xray/{verification_id}', {
      params: { path: { verification_id: verificationId } },
    }),
  );
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Poll until the screenshot is parsed (about 1 s per try). */
export async function waitForXray(
  verificationId: string,
  { tries = 30, intervalMs = 1000, fetchXray = getXray } = {},
): Promise<Xray> {
  let last: Xray | null = null;
  for (let i = 0; i < tries; i++) {
    last = await fetchXray(verificationId);
    if (last.status !== 'pending') return last;
    await sleep(intervalMs);
  }
  if (last) return last;
  throw new Error('x-ray not ready');
}

export async function sharedText(text: string, pincode: string | null): Promise<SharedTextResult> {
  return unwrap(
    await api.POST('/v1/ingest/shared-text', { body: { text, pincode: pincode ?? null } }),
  );
}

export async function getProduct(
  productId: string,
  pincode: string | null,
): Promise<ProductDetail> {
  return unwrap(
    await api.GET('/v1/catalog/products/{product_id}', {
      params: { path: { product_id: productId }, query: pincode ? { pincode } : {} },
    }),
  );
}
