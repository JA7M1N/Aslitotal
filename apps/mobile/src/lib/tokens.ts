/** Our API tokens (not platform credentials), kept in the OS keystore. */
import { secureStorage } from './secureStorage';

const KEY = 'asli.tokens';

export type Tokens = { access_token: string; refresh_token: string; auth_provider: string };

let cached: Tokens | null | undefined;

export async function loadTokens(): Promise<Tokens | null> {
  if (cached !== undefined) return cached;
  const raw = await secureStorage.get(KEY);
  cached = raw ? (JSON.parse(raw) as Tokens) : null;
  return cached;
}

export async function saveTokens(t: Tokens): Promise<void> {
  cached = t;
  await secureStorage.set(KEY, JSON.stringify(t));
}

export async function clearTokens(): Promise<void> {
  cached = null;
  await secureStorage.remove(KEY);
}

export function resetTokenCache(): void {
  cached = undefined;
}
