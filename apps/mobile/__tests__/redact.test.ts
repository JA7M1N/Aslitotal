import samples from '@/features/ocr/__fixtures__/ocr_samples.json';
import { containsPii, redactBlocks, redactLines } from '@/features/ocr/redact';

type Sample = { name: string; pincode: string; lines: string[]; expected: string[] };

describe('redactLines (shared fixtures with the Python redactor)', () => {
  it('has 10 sample OCR outputs', () => {
    expect(samples).toHaveLength(10);
  });

  it.each((samples as Sample[]).map((s) => [s.name, s] as const))('%s', (_name, s) => {
    const got = redactLines(s.lines, s.pincode);
    expect(got).toEqual(s.expected);
    expect(containsPii(got.join('\n'))).toBe(false);
  });
});

describe('redactBlocks', () => {
  it('orders blocks top-to-bottom before applying address rules', () => {
    const out = redactBlocks(
      [
        { text: 'Flat 9, MG Road', bbox: [0, 40, 100, 10] },
        { text: 'Deliver to', bbox: [0, 20, 100, 10] },
        { text: 'Item total ₹99', bbox: [0, 60, 100, 10] },
      ],
      '560034',
    );
    expect(out.map((b) => b.text)).toEqual([
      'Deliver to [address]',
      'Flat [address]',
      'Item total ₹99',
    ]);
  });

  it('detects leftover PII', () => {
    expect(containsPii('call 9876543210')).toBe(true);
    expect(containsPii('mail a@b.in')).toBe(true);
    expect(containsPii('Item total ₹245')).toBe(false);
  });
});
