/**
 * Random per-install id: identifies the anonymous device session (POST /v1/auth/device).
 * It identifies the install only; it is not derived from any hardware or account identifier.
 */
import { secureStorage } from './secureStorage';

const KEY = 'asli.device_id';
let cached: string | null = null;

function randomId(): string {
  const bytes = new Uint8Array(16);
  if (globalThis.crypto?.getRandomValues) {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export async function getDeviceId(): Promise<string> {
  if (cached) return cached;
  let id = await secureStorage.get(KEY);
  if (!id) {
    id = randomId();
    await secureStorage.set(KEY, id);
  }
  cached = id;
  return id;
}

/** After account deletion: forget this install's id so the next session starts unlinked. */
export async function resetDeviceId(): Promise<void> {
  cached = null;
  await secureStorage.set(KEY, randomId());
}
