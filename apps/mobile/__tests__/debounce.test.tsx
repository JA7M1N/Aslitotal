import { act, renderHook } from '@testing-library/react-native';

import { SEARCH_DEBOUNCE_MS, useDebouncedValue } from '@/lib/useDebounce';

describe('useDebouncedValue', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('only updates after the value has been stable for 300 ms', async () => {
    expect(SEARCH_DEBOUNCE_MS).toBe(300);
    const { result, rerender } = await renderHook(({ v }: { v: string }) => useDebouncedValue(v), {
      initialProps: { v: 'a' },
    });
    expect(result.current).toBe('a');
    await rerender({ v: 'at' });
    await act(async () => jest.advanceTimersByTime(200));
    await rerender({ v: 'atta' });
    await act(async () => jest.advanceTimersByTime(299));
    expect(result.current).toBe('a');
    await act(async () => jest.advanceTimersByTime(1));
    expect(result.current).toBe('atta');
  });
});
