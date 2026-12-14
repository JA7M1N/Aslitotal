import { render, screen } from '@testing-library/react-native';

import Home from '@/app/index';

const mockFetch = jest.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

describe('Home', () => {
  afterEach(() => mockFetch.mockReset());

  it('shows "API: ok" when the health check succeeds', async () => {
    mockFetch.mockResolvedValue({
      ok: true,
      json: async () => ({ status: 'ok', db: true, redis: true }),
    });
    await render(<Home />);
    expect(await screen.findByText('API: ok')).toBeTruthy();
  });

  it('shows unreachable when the request fails', async () => {
    mockFetch.mockRejectedValue(new Error('offline'));
    await render(<Home />);
    expect(await screen.findByText('API: unreachable')).toBeTruthy();
  });
});
