import { getApiBaseUrl } from './config';

export type Health = { status: string; db: boolean; redis: boolean };

export async function fetchHealth(baseUrl: string = getApiBaseUrl()): Promise<Health> {
  const res = await fetch(`${baseUrl}/v1/health`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as Health;
}
