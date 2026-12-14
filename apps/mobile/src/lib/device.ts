/**
 * Random per-install id sent as X-Device-Id (anonymous user until sign-in lands in Prompt 11).
 * It identifies the install only; it is not derived from any hardware or account identifier.
 */
import * as SecureStore from 'expo-secure-store';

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
  let id = await SecureStore.getItemAsync(KEY);
  if (!id) {
    id = randomId();
    await SecureStore.setItemAsync(KEY, id);
  }
  cached = id;
  return id;
}
