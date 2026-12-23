import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as Sentry from '@sentry/react-native';
import { fireEvent, render, screen } from '@testing-library/react-native';

import CompareTab from '@/app/(tabs)/compare';
import { isCityLive } from '@/lib/launch';
import { scrubEvent, scrubText } from '@/lib/scrub';
import { initSentry } from '@/lib/sentry';
import { useSettings } from '@/state/settings';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));
jest.mock('@/features/search/SearchScreen', () => {
  const { Text } = jest.requireActual('react-native');
  return { SearchScreen: () => <Text>search-screen</Text> };
});
jest.mock('@/lib/api', () => ({
  authFetch: (req: Request) => (globalThis.fetch as jest.Mock)(req),
}));

function json(body: unknown, status = 200) {
  return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
}

async function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await render(
    <QueryClientProvider client={client}>
      <CompareTab />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  globalThis.fetch = jest.fn((input: RequestInfo) => {
    const url = typeof input === 'string' ? input : input.url;
    if (url.endsWith('/v1/launch')) return json({ cities: ['Bengaluru'] });
    if (url.endsWith('/v1/waitlist'))
      return json({ pincode: '110001', city: 'New Delhi', joined: true }, 201);
    return json({}, 404);
  }) as unknown as typeof fetch;
});

test('isCityLive fails open until the config loads', () => {
  expect(isCityLive('Delhi', undefined)).toBe(true);
  expect(isCityLive('bengaluru', { cities: ['Bengaluru'] })).toBe(true);
  expect(isCityLive('New Delhi', { cities: ['Bengaluru'] })).toBe(false);
  expect(isCityLive(null, { cities: ['Bengaluru'] })).toBe(false);
});

test('launch city shows comparison', async () => {
  useSettings.setState({ pincode: '560034', city: 'Bengaluru' });
  await renderTab();
  expect(await screen.findByText('search-screen')).toBeTruthy();
});

test('other city shows the waitlist and keeps Fee X-ray', async () => {
  useSettings.setState({ pincode: '110001', city: 'New Delhi' });
  await renderTab();
  expect(await screen.findByText('Not in your city yet')).toBeTruthy();
  expect(screen.getByText('Open Fee X-ray')).toBeTruthy();
  await fireEvent.press(screen.getByText('Join waitlist'));
  expect(await screen.findByText(/You're on the waitlist/)).toBeTruthy();
  const calls = (globalThis.fetch as jest.Mock).mock.calls.map(([r]) =>
    typeof r === 'string' ? r : r.url,
  );
  expect(calls.some((u: string) => u.endsWith('/v1/waitlist'))).toBe(true);
});

test('sentry is off without a DSN and scrubs with one', () => {
  expect(initSentry('')).toBe(false);
  expect(Sentry.init).not.toHaveBeenCalled();
  expect(initSentry('https://k@o0.ingest.sentry.io/1')).toBe(true);
  const opts = (Sentry.init as jest.Mock).mock.calls[0][0];
  expect(opts.attachScreenshot).toBe(false);
  const ev = opts.beforeSend({ user: { id: 'u' }, message: 'call 9876543210 a@b.co' });
  expect(ev).toEqual({ user: undefined, message: 'call [phone] [email]' });
});

test('scrubText rounds coordinates', () => {
  expect(scrubText('lat=12.971598 lng=77.594566')).toBe('lat=12.972 lng=77.595');
  expect(scrubEvent({ headers: { authorization: 'Bearer x' } })).toEqual({
    headers: { authorization: '[redacted]' },
  });
});
