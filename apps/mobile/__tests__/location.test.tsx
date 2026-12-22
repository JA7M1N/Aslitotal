import { fireEvent, render, screen } from '@testing-library/react-native';

import { LocationScreen, type LocationDeps } from '@/features/onboarding/LocationScreen';
import { ApiError } from '@/lib/api';

import { SAMPLE_PINCODE } from './helpers';

function deps(over: Partial<LocationDeps> = {}): LocationDeps {
  return {
    requestPermission: jest.fn(async () => true),
    currentPosition: jest.fn(async () => ({ lat: 12.935249, lng: 77.62459 })),
    resolve: jest.fn(async () => ({ pincode: '560034', city: 'Bengaluru' })),
    pincodeDetails: jest.fn(async () => SAMPLE_PINCODE as never),
    ...over,
  };
}

describe('LocationScreen', () => {
  it('validates a manual pincode before calling the API', async () => {
    const d = deps();
    await render(<LocationScreen onConfirm={jest.fn()} deps={d} />);
    await fireEvent.changeText(screen.getByTestId('pincode-input'), '5600');
    await fireEvent.press(screen.getByTestId('check-pincode'));
    expect(screen.getByText('Enter a valid 6-digit pincode.')).toBeTruthy();
    expect(d.pincodeDetails).not.toHaveBeenCalled();
  });

  it('checks a pincode, shows platform chips and confirms', async () => {
    const onConfirm = jest.fn();
    const d = deps();
    await render(<LocationScreen onConfirm={onConfirm} deps={d} />);
    await fireEvent.changeText(screen.getByTestId('pincode-input'), '56a0034');
    await fireEvent.press(screen.getByTestId('check-pincode'));
    expect(d.pincodeDetails).toHaveBeenCalledWith('560034');
    expect(await screen.findByLabelText('Zepto: available')).toBeTruthy();
    expect(screen.getByLabelText('DMart Ready: not available')).toBeTruthy();
    expect(screen.getByLabelText('Blinkit: not checked yet')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('confirm-location'));
    expect(onConfirm).toHaveBeenCalledWith('560034', 'Bengaluru');
  });

  it('says when a pincode is not covered', async () => {
    const d = deps({
      pincodeDetails: jest.fn(async () => Promise.reject(new ApiError(404, 'not_found', ''))),
    });
    await render(<LocationScreen onConfirm={jest.fn()} deps={d} />);
    await fireEvent.changeText(screen.getByTestId('pincode-input'), '799999');
    await fireEvent.press(screen.getByTestId('check-pincode'));
    expect(await screen.findByText("We don't cover this pincode yet.")).toBeTruthy();
  });

  it('shows a rationale first, then rounds coordinates to 3 dp', async () => {
    const d = deps();
    await render(<LocationScreen onConfirm={jest.fn()} deps={d} />);
    await fireEvent.press(screen.getByTestId('use-my-location'));
    expect(screen.getByTestId('location-rationale')).toBeTruthy();
    expect(d.requestPermission).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('allow-location'));
    expect(d.resolve).toHaveBeenCalledWith(12.935, 77.625);
    expect(await screen.findByTestId('platform-chips')).toBeTruthy();
    expect(screen.getByTestId('pincode-input').props.value).toBe('560034');
  });

  it('falls back to manual entry when permission is denied', async () => {
    const d = deps({ requestPermission: jest.fn(async () => false) });
    await render(<LocationScreen onConfirm={jest.fn()} deps={d} />);
    await fireEvent.press(screen.getByTestId('use-my-location'));
    await fireEvent.press(screen.getByTestId('allow-location'));
    expect(
      await screen.findByText('Location permission was not given. Enter your pincode instead.'),
    ).toBeTruthy();
    expect(d.currentPosition).not.toHaveBeenCalled();
  });

  it('can back out of the rationale', async () => {
    await render(<LocationScreen onConfirm={jest.fn()} deps={deps()} />);
    await fireEvent.press(screen.getByTestId('use-my-location'));
    await fireEvent.press(screen.getByTestId('not-now'));
    expect(screen.getByTestId('pincode-input')).toBeTruthy();
  });
});
