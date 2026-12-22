import { act, fireEvent, render, screen } from '@testing-library/react-native';

import { SearchScreen } from '@/features/search/SearchScreen';
import type { ProductSummary } from '@/lib/api';
import { useCart } from '@/state/cart';

import { withQuery } from './helpers';

const ATTA: ProductSummary = {
  id: 'p-atta',
  brand: 'Aashirvaad',
  name: 'Shudh Chakki Atta',
  variant: 'whole wheat',
  net_qty: 5000,
  unit: 'g',
  pack_count: 1,
  category: 'staples',
  is_golden: true,
  unit_basis: 'per 100 g',
  prices: {
    price_min_paise: 24900,
    price_max_paise: 27900,
    unit_price_min_paise: 498,
    unit_price_max_paise: 558,
    platform_count: 7,
  },
};
const MAGGI: ProductSummary = {
  ...ATTA,
  id: 'p-maggi',
  brand: 'Maggi',
  name: 'Masala Noodles',
  net_qty: 70,
  pack_count: 4,
  prices: null,
};

async function type(text: string) {
  await fireEvent.changeText(screen.getByTestId('search-input'), text);
  await act(async () => jest.advanceTimersByTime(300));
}

describe('SearchScreen', () => {
  beforeEach(() => {
    jest.useFakeTimers();
    useCart.getState().clear();
  });
  afterEach(() => jest.useRealTimers());

  it('debounces input and searches once with the final text', async () => {
    const search = jest.fn(async () => [ATTA, MAGGI]);
    await render(withQuery(<SearchScreen pincode="560034" search={search} />));
    expect(screen.getByText('Search for items to build your cart.')).toBeTruthy();
    await fireEvent.changeText(screen.getByTestId('search-input'), 'at');
    await act(async () => jest.advanceTimersByTime(100));
    await type('atta');
    expect(search).toHaveBeenCalledTimes(1);
    expect(search).toHaveBeenCalledWith('atta', '560034');
    expect(await screen.findByText('Shudh Chakki Atta')).toBeTruthy();
    expect(screen.getByText('5 kg')).toBeTruthy();
    expect(screen.getByText('4 x 70 g')).toBeTruthy();
    expect(screen.getByText(/₹249–₹279/)).toBeTruthy();
    expect(screen.getByText(/₹4\.98–₹5\.58 per 100 g on 7 apps/)).toBeTruthy();
  });

  it('adds items and changes quantity with the stepper', async () => {
    await render(withQuery(<SearchScreen pincode="560034" search={async () => [ATTA, MAGGI]} />));
    await type('atta');
    await screen.findByText('Shudh Chakki Atta');
    await fireEvent.press(screen.getByLabelText('Add Aashirvaad Shudh Chakki Atta 5 kg to cart'));
    await fireEvent.press(screen.getByTestId('qty-p-atta-inc'));
    await fireEvent.press(screen.getByTestId('qty-p-maggi-add'));
    expect(screen.getByTestId('qty-p-atta-qty')).toHaveTextContent('2');
    expect(screen.getByTestId('cart-count')).toHaveTextContent('3 items in cart · View cart');
    await fireEvent.press(screen.getByTestId('qty-p-maggi-dec'));
    expect(screen.getByTestId('cart-count')).toHaveTextContent('2 items in cart · View cart');
    expect(useCart.getState().items).toEqual([
      { productId: 'p-atta', title: 'Aashirvaad Shudh Chakki Atta 5 kg', qty: 2 },
    ]);
  });

  it('shows the empty state', async () => {
    await render(withQuery(<SearchScreen pincode={null} search={async () => []} />));
    await type('zzz');
    expect(await screen.findByTestId('search-empty')).toHaveTextContent('No products match "zzz".');
  });

  it('shows the error state with a retry', async () => {
    const search = jest
      .fn<Promise<ProductSummary[]>, [string, string | null]>()
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce([ATTA]);
    await render(withQuery(<SearchScreen pincode={null} search={search} />));
    await type('atta');
    expect(await screen.findByTestId('search-error')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Shudh Chakki Atta')).toBeTruthy();
  });

  it('shows the offline banner when there is no connection', async () => {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const netinfo = require('@react-native-community/netinfo');
    netinfo.useNetInfo.mockReturnValueOnce({ isConnected: false });
    await render(withQuery(<SearchScreen pincode={null} search={async () => []} />));
    expect(screen.getByTestId('offline-banner')).toBeTruthy();
  });
});
