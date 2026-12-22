import { fireEvent, render, screen } from '@testing-library/react-native';

import { buildIngestPayload } from '@/features/ocr/ingest';
import type { MyVerification } from '@/features/verify/api';
import { ThanksScreen } from '@/features/verify/ThanksScreen';
import { verificationLine, VerificationsList } from '@/features/verify/VerificationsList';
import i18n from '@/i18n';

jest.mock('expo-secure-store', () => ({
  getItemAsync: jest.fn(async () => null),
  setItemAsync: jest.fn(async () => undefined),
}));

const t = i18n.t as unknown as (k: string, o?: object) => string;

function v(over: Partial<MyVerification>): MyVerification {
  return {
    verification_id: 'v1',
    status: 'matched',
    platform_id: 'zepto',
    quote_id: 'q1',
    quote_link: 'linked',
    actual_total_paise: 24100,
    error_paise: 300,
    created_at: '2026-12-22T18:00:00Z',
    ...over,
  };
}

describe('verification lines', () => {
  it('describes how close the quote was', () => {
    expect(verificationLine(v({}), t)).toBe('Our total was within ₹3');
    expect(verificationLine(v({ error_paise: 2500 }), t)).toBe(
      'Checkout was ₹25 more than we said',
    );
    expect(verificationLine(v({ error_paise: -1500 }), t)).toBe(
      'Checkout was ₹15 less than we said',
    );
    expect(
      verificationLine(v({ status: 'parsed', error_paise: null, quote_link: 'unlinked' }), t),
    ).toBe('Different items from the quote, kept as a price contribution');
    expect(verificationLine(v({ status: 'pending', error_paise: null }), t)).toBe('Reading…');
  });

  it('lists the user verifications, or an empty state', async () => {
    await render(
      <VerificationsList items={[v({}), v({ verification_id: 'v2', platform_id: null })]} />,
    );
    expect(screen.getByTestId('verification-v1')).toHaveTextContent(/Zepto · ₹241/);
    expect(screen.getByTestId('verification-v2')).toHaveTextContent(/Unknown app/);
    await render(<VerificationsList items={[]} />);
    expect(screen.getByTestId('no-verifications')).toBeTruthy();
  });
});

describe('ThanksScreen', () => {
  it('shows how many people near you this helps', async () => {
    const onSeeXray = jest.fn();
    await render(<ThanksScreen peopleHelped={1240} onSeeXray={onSeeXray} />);
    expect(screen.getByTestId('people-helped')).toHaveTextContent(
      'You helped improve accuracy for 1,240 people near you.',
    );
    await fireEvent.press(screen.getByTestId('see-xray'));
    expect(onSeeXray).toHaveBeenCalled();
  });

  it('falls back to a general message when the count is small or unknown', async () => {
    await render(<ThanksScreen peopleHelped={1} onSeeXray={jest.fn()} />);
    expect(screen.getByTestId('people-helped')).toHaveTextContent(
      /helps make totals more accurate/,
    );
  });
});

describe('verification payload', () => {
  it('carries the quote id it verifies', () => {
    const p = buildIngestPayload({
      blocks: [{ text: 'To Pay ₹241', bbox: [0, 0, 1, 1] }],
      pincode: '560034',
      capturedAt: new Date(0),
      quoteId: 'q1',
    });
    expect(p.quote_id).toBe('q1');
    expect(
      buildIngestPayload({ blocks: [], pincode: '560034', capturedAt: new Date(0) }).quote_id,
    ).toBeUndefined();
  });
});
