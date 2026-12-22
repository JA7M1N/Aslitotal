import { act, fireEvent, render, screen, within } from '@testing-library/react-native';

import { ResultsScreen } from '@/features/compare/ResultsScreen';
import { SearchScreen } from '@/features/search/SearchScreen';
import type { ProductSummary, Schemas } from '@/lib/api';

import { NOW, singleQuote } from './compareFixtures';
import { withQuery } from './helpers';

const CARD: Schemas['SponsoredCard'] = {
  placement_id: 'sp-1',
  slot: 'substitute_suggestion',
  label: 'Sponsored',
  brand: 'BrandCo',
  product: {
    id: 'p-ghee',
    brand: 'BrandCo',
    name: 'Cow Ghee',
    variant: null,
    net_qty: 500,
    unit: 'ml',
    pack_count: 1,
    category: 'dairy',
  },
};

const DISCLOSURE =
  'We may earn a commission if you order via our links. This never changes the ranking.';

describe('affiliate disclosure and sponsored placements', () => {
  it('shows the disclosure on the comparison screen', async () => {
    await render(<ResultsScreen quote={singleQuote()} now={NOW} />);
    expect(screen.getByTestId('affiliate-disclosure')).toHaveTextContent(DISCLOSURE);
  });

  it('renders sponsorships with a visible label, outside the ranked options', async () => {
    const plain = singleQuote();
    const view = await render(<ResultsScreen quote={plain} now={NOW} />);
    const optionsBefore = screen.queryAllByTestId(/^option-/).map((n) => n.props.testID);
    expect(screen.queryByTestId('sponsored-sp-1')).toBeNull();
    await view.rerender(<ResultsScreen quote={{ ...plain, sponsored: [CARD] }} now={NOW} />);
    const card = screen.getByTestId('sponsored-sp-1');
    expect(within(card).getByTestId('sponsored-label')).toHaveTextContent('Sponsored · BrandCo');
    expect(screen.queryAllByTestId(/^option-/).map((n) => n.props.testID)).toEqual(optionsBefore);
  });

  it('labels a search_top sponsorship above the results', async () => {
    const atta: ProductSummary = {
      id: 'p-atta',
      brand: 'Aashirvaad',
      name: 'Shudh Chakki Atta',
      variant: null,
      net_qty: 5000,
      unit: 'g',
      pack_count: 1,
      category: 'staples',
      is_golden: true,
      unit_basis: 'per 100 g',
      prices: null,
    };
    const search = jest.fn(async () => ({
      results: [atta],
      sponsored: [{ ...CARD, slot: 'search_top' as const, placement_id: 'sp-2' }],
    }));
    jest.useFakeTimers();
    await render(withQuery(<SearchScreen pincode="560034" search={search} />));
    await fireEvent.changeText(screen.getByTestId('search-input'), 'atta');
    await act(async () => jest.advanceTimersByTime(300));
    expect(await screen.findByTestId('sponsored-sp-2')).toBeTruthy();
    expect(screen.getByText('Sponsored · BrandCo')).toBeTruthy();
    expect(screen.getByTestId('result-p-atta')).toBeTruthy();
    jest.useRealTimers();
  });
});
