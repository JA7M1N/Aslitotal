import { fireEvent, render, screen, within } from '@testing-library/react-native';

import { ResultsScreen } from '@/features/compare/ResultsScreen';
import { checklistText, orderOptions, totalsFromLines } from '@/features/compare/logic';
import { addAnalyticsListener } from '@/lib/analytics';
import { confidenceLevel, formatRange, minutesAgo } from '@/lib/format';
import { useActivity } from '@/state/activity';

import { NOW, singleQuote, withLowConfidence, withMissing, withSplit } from './compareFixtures';

jest.mock('expo-clipboard', () => ({ setStringAsync: jest.fn(async () => true) }));
// eslint-disable-next-line @typescript-eslint/no-require-imports
const Clipboard = require('expo-clipboard');

describe('range and labels', () => {
  it('formats ranges', () => {
    expect(formatRange(41200, 44700)).toBe('₹412–₹447');
    expect(formatRange(41250, 41250)).toBe('₹412.50');
    expect(formatRange(0, 4500)).toBe('₹0–₹45');
  });
  it('maps confidence to pills', () => {
    expect([0.95, 0.8, 0.79, 0.6, 0.59].map(confidenceLevel)).toEqual([
      'high',
      'high',
      'medium',
      'medium',
      'low',
    ]);
  });
  it('computes minutes ago', () => {
    expect(minutesAgo('2026-01-01T00:00:00Z', new Date('2026-01-01T00:12:30Z'))).toBe(12);
    expect(minutesAgo(null, NOW)).toBeNull();
  });
});

describe('fee lines sum exactly to the totals', () => {
  it.each([
    ['single', singleQuote],
    ['split', withSplit],
    ['missing', withMissing],
  ])('%s', (_, make) => {
    for (const o of make().options) {
      if (o.rank == null) continue;
      expect(totalsFromLines(o)).toEqual({
        min: o.total_min,
        expected: o.total_expected,
        max: o.total_max,
      });
    }
  });
});

describe('ResultsScreen', () => {
  it('renders single options ranked, with range, badge and freshness', async () => {
    const events: string[] = [];
    const off = addAnalyticsListener((e) => events.push(e));
    await render(<ResultsScreen quote={singleQuote()} now={NOW} />);
    const { singles } = orderOptions(singleQuote());
    expect(singles.map((o) => o.platforms[0])).toEqual(['jiomart', 'zepto', 'blinkit']);
    expect(screen.getByTestId('option-jiomart-total')).toHaveTextContent('₹1,241');
    expect(screen.getByTestId('option-blinkit-range')).toHaveTextContent('Range ₹1,309–₹1,369');
    expect(screen.queryByTestId('option-jiomart-range')).toBeNull();
    expect(screen.getByTestId('option-jiomart-badge')).toHaveTextContent('Not yet verified');
    expect(screen.getAllByText('Prices seen 12 min ago').length).toBeGreaterThan(0);
    expect(screen.getByTestId('option-jiomart-confidence')).toHaveTextContent('High confidence');
    expect(screen.getByTestId('disclaimer')).toHaveTextContent(
      'Estimated totals. Fees vary by time, weather and account. Not affiliated with any platform.',
    );
    expect(events).toContain('compare_viewed');
    off();
  });

  it('shows the verified badge from accuracy stats', async () => {
    const q = singleQuote();
    q.options[0].accuracy_badge = { verified: true, pct_within_10: 87.2, n: 46 };
    await render(<ResultsScreen quote={q} now={NOW} />);
    expect(screen.getByTestId('option-jiomart-badge')).toHaveTextContent(
      'Verified: 87% within ₹10 at your area, n=46',
    );
  });

  it('expands a card into the fee breakdown and marks every assumed line estimated', async () => {
    const q = singleQuote();
    const blinkit = q.options.find((o) => o.platforms[0] === 'blinkit')!;
    blinkit.fee_lines = blinkit.fee_lines.map((f, i) => ({ ...f, assumed: i % 2 === 0 }));
    const events: string[] = [];
    const off = addAnalyticsListener((e) => events.push(e));
    await render(<ResultsScreen quote={q} now={NOW} />);
    await fireEvent.press(screen.getByTestId('option-blinkit-toggle'));
    const box = screen.getByTestId('option-blinkit-breakdown');
    for (const f of blinkit.fee_lines) {
      const row = within(box).getByTestId(`fee-blinkit-${f.fee_id}`);
      if (f.assumed) expect(row).toHaveTextContent(/\(estimated\)/);
      else expect(row).not.toHaveTextContent(/\(estimated\)/);
    }
    expect(within(box).getByText('Expected total')).toBeTruthy();
    expect(events).toContain('option_expanded');
    off();
  });

  it('highlights the split after the single apps and shows the saving', async () => {
    const q = withSplit();
    await render(<ResultsScreen quote={q} now={NOW} />);
    const card = screen.getByTestId('option-jiomart-zepto');
    expect(within(card).getByText(/^Split across 2 apps · Saves ₹/)).toBeTruthy();
    expect(within(card).getByText('#1 JioMart + Zepto')).toBeTruthy();
    expect(screen.getByTestId('open-jiomart-zepto-jiomart')).toBeTruthy();
    expect(screen.getByTestId('open-jiomart-zepto-zepto')).toBeTruthy();
  });

  it('labels missing and substituted items clearly', async () => {
    await render(<ResultsScreen quote={withMissing()} now={NOW} />);
    await fireEvent.press(screen.getByTestId('option-jiomart-toggle'));
    const o = withMissing().options[0];
    expect(screen.getByTestId(`substitute-${o.lines![1].product_id}`)).toHaveTextContent(
      'Not identical: similar pack, unit price ₹54/100 g (for Amul Butter 100 g)',
    );
    expect(screen.getByTestId(`missing-${o.missing[0].product_id}`)).toHaveTextContent(
      'Not available: Amul Fresh Paneer 200 g',
    );
    expect(screen.getByText('Missing items (priced at the cheapest elsewhere)')).toBeTruthy();
  });

  it('shows low confidence', async () => {
    await render(<ResultsScreen quote={withLowConfidence()} now={NOW} />);
    expect(screen.getByTestId('option-jiomart-confidence')).toHaveTextContent('Low confidence');
  });

  it('opens the checklist, copies it, then clicks out', async () => {
    const click = jest.fn(async () => ({ url: 'https://www.jiomart.com', click_ref: 'r1' }));
    const openUrl = jest.fn(async () => true);
    const events: string[] = [];
    const off = addAnalyticsListener((e) => events.push(e));
    await render(<ResultsScreen quote={singleQuote()} now={NOW} click={click} openUrl={openUrl} />);
    await fireEvent.press(screen.getByTestId('open-jiomart-jiomart'));
    expect(screen.getByTestId('checklist-sheet')).toBeTruthy();
    expect(screen.getByText('2 x Amul Butter 100 g')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('copy-list'));
    expect(Clipboard.setStringAsync).toHaveBeenCalledWith(
      checklistText(singleQuote().options[0], 'jiomart'),
    );
    expect(screen.getByText('Copied')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('open-platform'));
    const option = singleQuote().options[0];
    expect(click).toHaveBeenCalledWith(option.option_id, 'jiomart');
    expect(openUrl).toHaveBeenCalledWith('https://www.jiomart.com');
    expect(events).toEqual(expect.arrayContaining(['checklist_copied', 'deeplink_clicked']));
    expect(useActivity.getState().lastClickPlatform).toBe('jiomart');
    expect(useActivity.getState().lastClickQuoteId).toBe(singleQuote().quote_id);
    off();
  });
});

describe('verify checkout', () => {
  it('starts a verification for this quote', async () => {
    const onVerify = jest.fn();
    await render(<ResultsScreen quote={singleQuote()} now={NOW} onVerify={onVerify} />);
    await fireEvent.press(screen.getByTestId('verify-checkout'));
    expect(onVerify).toHaveBeenCalledWith(singleQuote().quote_id);
  });
});

describe('checklist text', () => {
  it('lists items and quantities, substitutes and missing items', () => {
    const o = withMissing().options[0];
    expect(checklistText(o, 'jiomart')).toBe(
      [
        'JioMart list:',
        '- 1 x Amul Butter 500 g',
        '- 2 x Mother Dairy Butter 100 g (instead of Amul Butter 100 g)',
        '',
        'Not available here:',
        '- Amul Fresh Paneer 200 g',
      ].join('\n'),
    );
  });

  it('only lists the items for that side of a split', () => {
    const split = withSplit().options.find((o) => o.kind === 'split')!;
    expect(checklistText(split, 'jiomart').split('\n')).toEqual([
      'JioMart list:',
      '- 1 x Amul Butter 500 g',
    ]);
  });
});
