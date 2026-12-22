import { __setSender, addAnalyticsListener, sanitize, track } from '@/lib/analytics';
import { useSettings } from '@/state/settings';

jest.mock('@/lib/config', () => ({
  getApiBaseUrl: () => 'http://api.test',
  getGoogleWebClientId: () => '',
  getPosthog: () => ({ key: 'phc_test', host: 'https://ph.test' }),
}));

const sent: { url: string; body: Record<string, unknown> }[] = [];
beforeEach(() => {
  sent.length = 0;
  __setSender(async (url, body) => {
    sent.push({ url, body: JSON.parse(body) });
  });
  useSettings.setState({ analyticsConsent: false, analyticsId: null });
});

test('sends nothing while the analytics consent is off', () => {
  expect(track('compare_viewed', { pincode: '560034', options: 3 })).toBe(false);
  expect(track('search_performed', { query_length: 4 })).toBe(false);
  expect(sent).toEqual([]);
});

test('sends sanitised events to PostHog once consent is on, and stops when withdrawn', () => {
  useSettings.getState().setAnalyticsConsent(true);
  const id = useSettings.getState().analyticsId;
  expect(id).toMatch(/^[0-9a-f]{32}$/);
  expect(track('alert_created', { pincode: '560034', target: 'price' })).toBe(true);
  expect(sent).toHaveLength(1);
  expect(sent[0].url).toBe('https://ph.test/i/v0/e/');
  expect(sent[0].body).toMatchObject({
    api_key: 'phc_test',
    event: 'alert_created',
    distinct_id: id,
    properties: { pincode: '560034', target: 'price' },
  });

  useSettings.getState().setAnalyticsConsent(false);
  expect(useSettings.getState().analyticsId).toBeNull();
  expect(track('alert_created', { pincode: '560034' })).toBe(false);
  expect(sent).toHaveLength(1);
});

test('strips PII and free text from props', () => {
  expect(
    sanitize({
      pincode: '560034',
      lat: 12.97,
      lng: 77.59,
      name: 'Asha',
      query: 'amul butter',
      email: 'a@b.c',
      platform: 'zepto',
    }),
  ).toEqual({ pincode: '560034', platform: 'zepto' });
  expect(sanitize({ pincode: 'near MG Road' })).toEqual({});
});

test('local listeners only ever see sanitised props', () => {
  const seen: unknown[] = [];
  const off = addAnalyticsListener((_e, p) => seen.push(p));
  track('item_added', { source: 'search', title: 'Amul Taaza 1L' } as never);
  off();
  expect(seen).toEqual([{ source: 'search' }]);
});
