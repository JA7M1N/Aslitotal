import { fireEvent, render, screen } from '@testing-library/react-native';

import { WelcomeScreen } from '@/features/onboarding/WelcomeScreen';

describe('WelcomeScreen', () => {
  it('shows the value proposition and the not-affiliated line', async () => {
    await render(<WelcomeScreen onDone={jest.fn()} googleAvailable />);
    expect(screen.getByText('The real total for your cart, fees included.')).toBeTruthy();
    expect(screen.getByText('Not affiliated with any platform.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeTruthy();
  });

  it('continues without an account', async () => {
    const onDone = jest.fn();
    const startAnonymous = jest.fn(async () => ({}));
    await render(
      <WelcomeScreen onDone={onDone} startAnonymous={startAnonymous} googleAvailable={false} />,
    );
    expect(screen.getByText("Google sign-in isn't set up in this build.")).toBeTruthy();
    await fireEvent.press(screen.getByTestId('continue-anonymous'));
    expect(startAnonymous).toHaveBeenCalled();
    expect(onDone).toHaveBeenCalled();
  });

  it('still continues when the API is unreachable', async () => {
    const onDone = jest.fn();
    await render(
      <WelcomeScreen
        onDone={onDone}
        startAnonymous={jest.fn(async () => Promise.reject(new Error('offline')))}
      />,
    );
    await fireEvent.press(screen.getByTestId('continue-anonymous'));
    expect(onDone).toHaveBeenCalled();
  });

  it('signs in with Google, and stays put when cancelled or failed', async () => {
    const onDone = jest.fn();
    const signIn = jest
      .fn<Promise<boolean>, []>()
      .mockResolvedValueOnce(false)
      .mockRejectedValueOnce(new Error('nope'))
      .mockResolvedValueOnce(true);
    await render(<WelcomeScreen onDone={onDone} signIn={signIn} googleAvailable />);
    await fireEvent.press(screen.getByTestId('google-sign-in'));
    expect(onDone).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('google-sign-in'));
    expect(await screen.findByRole('alert')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('google-sign-in'));
    expect(onDone).toHaveBeenCalledTimes(1);
  });
});
