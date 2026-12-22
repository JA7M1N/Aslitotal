import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import { AlertForm } from '@/features/savings/AlertForm';
import type { Savings } from '@/features/savings/api';
import {
  feeTrend,
  monthLabel,
  rupeesInputToPaise,
  savingsShareLines,
} from '@/features/savings/logic';
import { MethodScreen } from '@/features/savings/MethodScreen';
import { SavingsScreen } from '@/features/savings/SavingsScreen';

const SAVINGS: Savings = {
  scope: 'household',
  household: { id: 'h1', name: 'Sharma home', members: 2 },
  method_url: '/docs/savings-method',
  months: [
    {
      month: '2026-12',
      fees_paid_paise: 10000,
      avoidable_fees_paise: 3500,
      savings_paise: 2000,
      checkouts: 2,
      top_fee_types: [
        { fee_type: 'delivery', amount_paise: 6000 },
        { fee_type: 'late_night', amount_paise: 3500 },
      ],
    },
    {
      month: '2026-11',
      fees_paid_paise: 5000,
      avoidable_fees_paise: 0,
      savings_paise: 0,
      checkouts: 1,
      top_fee_types: [{ fee_type: 'delivery', amount_paise: 5000 }],
    },
  ],
};

function handlers() {
  return {
    onShare: jest.fn(),
    onCreateHousehold: jest.fn(),
    onInvite: jest.fn(),
    onDeleteAlert: jest.fn(),
    onHowWeCalculate: jest.fn(),
  };
}

describe('savings logic', () => {
  it('labels months and builds the trend oldest first', () => {
    expect(monthLabel('2026-12')).toBe('Dec 2026');
    expect(feeTrend(SAVINGS.months)).toEqual([
      { month: '2026-11', fees: 5000, height: 0.5 },
      { month: '2026-12', fees: 10000, height: 1 },
    ]);
  });

  it('share card lines carry amounts only', () => {
    expect(savingsShareLines(SAVINGS.months[0]!)).toEqual([
      'Dec 2026',
      'Fees paid: ₹100',
      'Avoidable: ₹35',
      'Saved: ₹20',
    ]);
  });

  it('parses a rupee amount', () => {
    expect(rupeesInputToPaise('₹245')).toBe(24500);
    expect(rupeesInputToPaise('24.5')).toBe(2450);
    expect(rupeesInputToPaise('abc')).toBeNull();
    expect(rupeesInputToPaise('0')).toBeNull();
  });
});

describe('SavingsScreen', () => {
  it('shows month cards, top fees, the trend and a household', async () => {
    const h = handlers();
    await render(
      <SavingsScreen
        savings={SAVINGS}
        household={{ id: 'h1', name: 'Sharma home', members: 2, is_owner: true }}
        alerts={[]}
        {...h}
      />,
    );
    expect(screen.getByText('Sharma home: fees and savings')).toBeTruthy();
    expect(screen.getByTestId('month-2026-12')).toHaveTextContent(
      /Fees paid₹100Avoidable₹35Saved₹20/,
    );
    expect(screen.getByTestId('month-2026-12')).toHaveTextContent(
      /2 orders · Top fees: Delivery ₹60, Late night ₹35/,
    );
    expect(screen.getByTestId('month-2026-11')).toHaveTextContent(/1 order/);
    expect(screen.getByTestId('fee-trend')).toBeTruthy();
    expect(screen.getByTestId('household-name')).toHaveTextContent('Sharma home · 2 members');
    await fireEvent.press(screen.getByTestId('invite-household'));
    expect(h.onInvite).toHaveBeenCalledWith('h1');
    await fireEvent.press(screen.getByTestId('how-we-calculate'));
    expect(h.onHowWeCalculate).toHaveBeenCalled();
  });

  it('share card has no item names or addresses', async () => {
    const h = handlers();
    await render(<SavingsScreen savings={SAVINGS} household={null} alerts={[]} {...h} />);
    const card = screen.getByTestId('savings-share-card');
    expect(card).toHaveTextContent('AsliTotalDec 2026Fees paid: ₹100Avoidable: ₹35Saved: ₹20');
    await fireEvent.press(screen.getByTestId('share-savings'));
    expect(h.onShare).toHaveBeenCalledTimes(1);
  });

  it('offers to create a household, lists and removes alerts', async () => {
    const h = handlers();
    await render(
      <SavingsScreen
        savings={{ ...SAVINGS, scope: 'user', household: null, months: [] }}
        household={null}
        alerts={[
          {
            id: 'a1',
            product_id: 'p1',
            product_title: 'Amul Butter 500 g',
            pincode: '560034',
            target_price_paise: 25000,
            target_unit_price_paise: null,
            active: true,
            condition_met: false,
            last_notified_at: null,
          },
        ]}
        {...h}
      />,
    );
    expect(screen.getByTestId('savings-empty')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('create-household'));
    expect(h.onCreateHousehold).toHaveBeenCalled();
    expect(screen.getByTestId('alert-a1')).toHaveTextContent(/Amul Butter 500 g · below ₹250/);
    await fireEvent.press(screen.getByTestId('delete-alert-a1'));
    expect(h.onDeleteAlert).toHaveBeenCalledWith('a1');
  });

  it('explains how savings are calculated', async () => {
    await render(<MethodScreen />);
    expect(screen.getByTestId('method-savings')).toHaveTextContent(/Never below ₹0/);
  });
});

describe('AlertForm', () => {
  it('creates an alert at the typed price', async () => {
    const onCreate = jest.fn(async () => undefined);
    await render(<AlertForm onCreate={onCreate} suggestedPaise={26000} />);
    expect(screen.getByTestId('alert-target').props.value).toBe('260');
    await fireEvent.changeText(screen.getByTestId('alert-target'), '245');
    await fireEvent.press(screen.getByTestId('create-alert'));
    await waitFor(() => expect(screen.getByTestId('alert-created')).toBeTruthy());
    expect(onCreate).toHaveBeenCalledWith(24500);
  });
});
