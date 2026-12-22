import { authFetch } from '@/lib/api';
import { resetTokenCache } from '@/lib/tokens';

// eslint-disable-next-line @typescript-eslint/no-require-imports
const SecureStore = require('expo-secure-store');

jest.mock('expo-secure-store', () => {
  const store = new Map<string, string>();
  return {
    getItemAsync: jest.fn(async (k: string) => store.get(k) ?? null),
    setItemAsync: jest.fn(async (k: string, v: string) => void store.set(k, v)),
    deleteItemAsync: jest.fn(async (k: string) => void store.delete(k)),
    __store: store,
  };
});

const json = (status: number, body: unknown) =>
  ({ status, ok: status < 400, json: async () => body }) as Response;

const tokens = (n: number) => ({
  access_token: `access-${n}`,
  refresh_token: `refresh-${n}`,
  token_type: 'bearer',
  expires_in: 900,
  user_id: 'u1',
  auth_provider: 'anonymous',
});

describe('authFetch', () => {
  const mockFetch = jest.fn();
  beforeEach(() => {
    SecureStore.__store.clear();
    resetTokenCache();
    mockFetch.mockReset();
    globalThis.fetch = mockFetch as unknown as typeof fetch;
  });

  it('starts a device session, then refreshes once on 401', async () => {
    const seen: string[] = [];
    mockFetch.mockImplementation(async (input: Request | string, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.url;
      if (url.endsWith('/v1/auth/device')) return json(200, tokens(1));
      if (url.endsWith('/v1/auth/refresh')) {
        expect(JSON.parse(String(init?.body))).toEqual({ refresh_token: 'refresh-1' });
        return json(200, tokens(2));
      }
      const auth = (input as Request).headers.get('Authorization') ?? '';
      seen.push(auth);
      return auth === 'Bearer access-2' ? json(200, { ok: true }) : json(401, {});
    });
    const res = await authFetch(new Request('http://api/v1/carts'));
    expect(res.status).toBe(200);
    expect(seen).toEqual(['Bearer access-1', 'Bearer access-2']);
    expect(JSON.parse(SecureStore.__store.get('asli.tokens')).access_token).toBe('access-2');
  });
});
