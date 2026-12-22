import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { AppState } from 'react-native';

import { ReturnNudge } from '@/components/ReturnNudge';
import { RETURN_NUDGE_WINDOW_MS, shouldShowReturnNudge, useActivity } from '@/state/activity';

describe('shouldShowReturnNudge', () => {
  const t0 = 1_000_000;
  it('shows within 2 hours of a click-out, once', () => {
    expect(shouldShowReturnNudge(null, null, t0)).toBe(false);
    expect(shouldShowReturnNudge(t0, null, t0 + 60_000)).toBe(true);
    expect(shouldShowReturnNudge(t0, null, t0 + RETURN_NUDGE_WINDOW_MS + 1)).toBe(false);
    expect(shouldShowReturnNudge(t0, t0 + 5, t0 + 60_000)).toBe(false);
    expect(shouldShowReturnNudge(t0 + 10, t0 + 5, t0 + 60_000)).toBe(true); // a newer click-out
  });
});

describe('ReturnNudge', () => {
  it('appears when the app comes back to the foreground and opens the verifier', async () => {
    const listeners: ((s: string) => void)[] = [];
    jest.spyOn(AppState, 'addEventListener').mockImplementation((_, cb) => {
      listeners.push(cb as (s: string) => void);
      return { remove: jest.fn() } as never;
    });
    useActivity.setState({
      lastClickOutAt: Date.now() - 10 * 60_000,
      lastClickQuoteId: 'q-123',
      nudgeHandledAt: null,
    });
    const onVerify = jest.fn();
    await render(<ReturnNudge onVerify={onVerify} />);
    expect(screen.queryByTestId('return-nudge')).toBeNull();
    await act(async () => listeners.forEach((l) => l('active')));
    expect(screen.getByText('Ordered? Verify your total in 15 seconds')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('return-nudge-verify'));
    expect(onVerify).toHaveBeenCalledWith('q-123'); // verification is checked against that quote
    expect(screen.queryByTestId('return-nudge')).toBeNull();
    expect(useActivity.getState().nudgeHandledAt).not.toBeNull();
  });
});
