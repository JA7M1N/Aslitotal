import { fireEvent, render, screen } from '@testing-library/react-native';

import { CartScreen } from '@/features/cart/CartScreen';
import { ApiError } from '@/lib/api';
import { useCart } from '@/state/cart';

import { singleQuote } from './compareFixtures';

const LATE = () => new Date('2026-12-22T17:42:00Z'); // 11:12 PM IST
const DAY = () => new Date('2026-12-22T06:30:00Z'); // 12:00 PM IST

describe('CartScreen', () => {
  beforeEach(() => {
    useCart.getState().clear();
    useCart.getState().setRain('unknown');
    useCart.getState().add('p1', 'Amul Butter 100 g');
    useCart.getState().add('p1', 'Amul Butter 100 g');
    useCart.getState().add('p2', 'Aashirvaad Atta 5 kg');
  });

  it('shows the time context and compares with the rain answer', async () => {
    const compare = jest.fn(async () => singleQuote());
    const onResult = jest.fn();
    await render(<CartScreen pincode="560034" onResult={onResult} now={LATE} compare={compare} />);
    expect(screen.getByTestId('time-context')).toHaveTextContent(
      'Now 11:12 PM, late-night fees may apply',
    );
    await fireEvent.press(screen.getByTestId('rain-yes'));
    await fireEvent.press(screen.getByTestId('compare'));
    expect(compare).toHaveBeenCalledWith({
      items: [
        { product_id: 'p1', qty: 2 },
        { product_id: 'p2', qty: 1 },
      ],
      pincode: '560034',
      conditions: { rain: true },
      include_split: true,
    });
    expect(onResult).toHaveBeenCalledWith(singleQuote());
  });

  it('sends rain as unknown by default and no late-night note in the day', async () => {
    const compare = jest.fn(async () => singleQuote());
    await render(<CartScreen pincode="560034" onResult={jest.fn()} now={DAY} compare={compare} />);
    expect(screen.getByTestId('time-context')).toHaveTextContent(/^Now 12:00 PM$/);
    await fireEvent.press(screen.getByTestId('compare'));
    expect(compare).toHaveBeenCalledWith(expect.objectContaining({ conditions: { rain: null } }));
  });

  it('changes quantities with the stepper', async () => {
    await render(<CartScreen pincode="560034" onResult={jest.fn()} now={DAY} />);
    await fireEvent.press(screen.getByTestId('cart-p1-inc'));
    await fireEvent.press(screen.getByTestId('cart-p2-dec'));
    expect(useCart.getState().items).toEqual([
      { productId: 'p1', title: 'Amul Butter 100 g', qty: 3 },
    ]);
  });

  it('saves as a regular basket', async () => {
    const save = jest.fn(async () => 'cart-1');
    await render(<CartScreen pincode="560034" onResult={jest.fn()} now={DAY} saveRegular={save} />);
    await fireEvent(screen.getByTestId('regular-switch'), 'valueChange', true);
    expect(save).toHaveBeenCalledWith(
      null,
      '560034',
      [
        { product_id: 'p1', qty: 2 },
        { product_id: 'p2', qty: 1 },
      ],
      true,
    );
    expect(useCart.getState()).toMatchObject({ isRegular: true, savedCartId: 'cart-1' });
    expect(screen.getByText('Saved as a regular basket.')).toBeTruthy();
  });

  it('explains a rate limit', async () => {
    const compare = jest.fn(async () => Promise.reject(new ApiError(429, 'rate_limited', '')));
    await render(<CartScreen pincode="560034" onResult={jest.fn()} now={DAY} compare={compare} />);
    await fireEvent.press(screen.getByTestId('compare'));
    expect(screen.getByTestId('cart-error')).toHaveTextContent(
      'Too many comparisons. Wait a minute and try again.',
    );
  });

  it('shows the empty state', async () => {
    useCart.getState().clear();
    await render(<CartScreen pincode="560034" onResult={jest.fn()} now={DAY} />);
    expect(screen.getByTestId('cart-empty')).toBeTruthy();
  });
});
