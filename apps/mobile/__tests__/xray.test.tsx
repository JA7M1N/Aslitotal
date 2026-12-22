import { fireEvent, render, screen } from '@testing-library/react-native';
import type { ShareIntent } from 'expo-share-intent';

import fixture from './fixtures/xray_zepto.json';
import type { Xray } from '@/features/xray/api';
import { waitForXray } from '@/features/xray/api';
import { cheaperAlternatives, headline, shareCardLines } from '@/features/xray/logic';
import { classifyShare } from '@/features/xray/share';
import { XrayScreen } from '@/features/xray/XrayScreen';
import i18n from '@/i18n';

jest.mock('react-native-view-shot', () => ({
  captureRef: jest.fn(async () => 'file:///tmp/x.png'),
}));
jest.mock('expo-sharing', () => ({
  isAvailableAsync: jest.fn(async () => true),
  shareAsync: jest.fn(async () => undefined),
}));

const xray = fixture as unknown as Xray;

function intent(p: Partial<ShareIntent>): ShareIntent {
  return { files: null, type: null, webUrl: null, text: null, ...p };
}

describe('share handler classification', () => {
  it('routes a screenshot to the image path', () => {
    const item = classifyShare(
      intent({
        type: 'media',
        files: [
          {
            fileName: 'bill.png',
            mimeType: 'image/png',
            path: '/data/user/0/cache/bill.png',
            size: 1,
            width: 1,
            height: 1,
            duration: null,
          },
        ],
      }),
    );
    expect(item).toEqual({
      kind: 'image',
      uri: 'file:///data/user/0/cache/bill.png',
      mimeType: 'image/png',
    });
  });

  it('routes product text and links to the text path without duplicating the URL', () => {
    const url = 'https://www.zeptonow.com/pn/amul-butter/pvid/abc';
    expect(
      classifyShare(intent({ type: 'text', text: `Amul Butter 100 g ₹58 ${url}`, webUrl: url })),
    ).toEqual({
      kind: 'text',
      text: `Amul Butter 100 g ₹58 ${url}`,
    });
    expect(classifyShare(intent({ type: 'weburl', webUrl: url }))).toEqual({
      kind: 'text',
      text: url,
    });
  });

  it('ignores non-image files and empty shares', () => {
    expect(
      classifyShare(
        intent({
          type: 'file',
          files: [
            {
              fileName: 'a.pdf',
              mimeType: 'application/pdf',
              path: '/a.pdf',
              size: 1,
              width: null,
              height: null,
              duration: null,
            },
          ],
        }),
      ),
    ).toBeNull();
    expect(classifyShare(intent({ text: '  ' }))).toBeNull();
    expect(classifyShare(null)).toBeNull();
  });
});

describe('x-ray logic', () => {
  it('builds the headline from fees and fee share of cart', () => {
    expect(headline(xray, i18n.t)).toBe('You paid ₹65 in fees (77.4% of cart)');
    expect(headline({ ...xray, fee_pct_of_cart: null }, i18n.t)).toBe('You paid ₹65 in fees');
  });

  it('only claims savings when every item matched and the other app is cheaper', () => {
    expect(cheaperAlternatives(xray)).toEqual([]); // mock prices elsewhere are higher
    const cheap = {
      ...xray,
      alternatives: [
        { ...xray.alternatives[0]!, platform_id: 'blinkit', total_expected: 12900 },
        { ...xray.alternatives[0]!, platform_id: 'zepto', total_expected: 100 }, // same app
        {
          ...xray.alternatives[0]!,
          platform_id: 'dmart_ready',
          total_expected: 100,
          excluded_reason: 'below_min_order',
        },
      ],
    };
    expect(cheaperAlternatives(cheap).map((r) => [r.alt.platform_id, r.saving])).toEqual([
      ['blinkit', 2000],
    ]);
    expect(cheaperAlternatives({ ...cheap, unmatched_items: 1 })).toEqual([]);
  });

  it('keeps item names off the share card unless opted in', () => {
    expect(shareCardLines(xray, false)).toEqual({ fees: '₹65', avoidable: '₹35', items: [] });
    expect(shareCardLines(xray, true).items).toEqual([
      'Amul Taaza Toned Milk 500 ml',
      'Tata Salt 1 kg',
    ]);
  });

  it('polls until the screenshot is parsed', async () => {
    const fetchXray = jest
      .fn()
      .mockResolvedValueOnce({ ...xray, status: 'pending' })
      .mockResolvedValueOnce(xray);
    await expect(waitForXray('v1', { intervalMs: 0, fetchXray })).resolves.toBe(xray);
    expect(fetchXray).toHaveBeenCalledTimes(2);
  });
});

describe('XrayScreen', () => {
  it('renders fees, explanations, and what was avoidable', async () => {
    await render(<XrayScreen xray={xray} share={jest.fn()} />);
    expect(screen.getByTestId('xray-headline')).toHaveTextContent(
      'You paid ₹65 in fees (77.4% of cart)',
    );
    expect(screen.getByTestId('fee-delivery')).toHaveTextContent(/Delivery Fee₹30/);
    expect(screen.getByTestId('fee-late_night')).toHaveTextContent(/Order before 11 PM\./);
    expect(screen.getByTestId('xray-avoidable')).toHaveTextContent('₹35 was avoidable');
    expect(screen.getByTestId('xray-no-cheaper')).toHaveTextContent(
      'No cheaper app for this cart right now.',
    );
    expect(screen.getAllByText(/Not affiliated with any platform/).length).toBeGreaterThan(0);
  });

  it('shares the card without item names by default, with them when toggled', async () => {
    const share = jest.fn(async () => undefined);
    await render(<XrayScreen xray={xray} share={share} />);
    expect(screen.getByTestId('share-card')).not.toHaveTextContent(/Amul/);
    await fireEvent.press(screen.getByTestId('share-xray'));
    expect(share).toHaveBeenCalledTimes(1);
    await fireEvent(screen.getByTestId('include-items'), 'valueChange', true);
    expect(screen.getByTestId('share-card')).toHaveTextContent(/Amul Taaza/);
  });

  it('shows a clear message for an unreadable screenshot', async () => {
    await render(
      <XrayScreen xray={{ ...xray, status: 'rejected', parsed: null }} share={jest.fn()} />,
    );
    expect(screen.getByTestId('xray-unreadable')).toBeTruthy();
  });
});

describe('XrayScreen alternatives', () => {
  it('lists other apps and marks a fair saving', async () => {
    const alt = xray.alternatives[0]!;
    const cheap = {
      ...xray,
      alternatives: [
        {
          ...alt,
          platform_id: 'blinkit',
          total_min: 12000,
          total_expected: 12900,
          total_max: 13500,
        },
        alt,
      ],
    };
    await render(<XrayScreen xray={cheap} share={jest.fn()} />);
    expect(screen.getByTestId('alt-blinkit')).toHaveTextContent(/₹120–₹135 · save ₹20/);
    expect(screen.getByTestId(`alt-${alt.platform_id}`)).not.toHaveTextContent(/save/);
    expect(screen.queryByTestId('xray-no-cheaper')).toBeNull();
  });
});
