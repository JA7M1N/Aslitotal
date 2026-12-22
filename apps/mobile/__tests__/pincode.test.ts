import { isValidPincode, normalisePincode, roundCoord } from '@/lib/pincode';

describe('pincode validator', () => {
  it.each(['560034', '110001', ' 560 034 '])('accepts %p', (p) => {
    expect(isValidPincode(p)).toBe(true);
  });
  it.each(['', '56003', '5600345', '060034', '56003a', 'abcdef'])('rejects %p', (p) => {
    expect(isValidPincode(p)).toBe(false);
  });
  it('normalises spaces', () => expect(normalisePincode(' 560 034')).toBe('560034'));
});

describe('roundCoord', () => {
  it('rounds to 3 dp before sending', () => {
    expect(roundCoord(12.935249)).toBe(12.935);
    expect(roundCoord(77.62459)).toBe(77.625);
    expect(roundCoord(-0.0004)).toBe(-0);
  });
});
