export const PINCODE_RE = /^[1-9][0-9]{5}$/;

export function normalisePincode(input: string): string {
  return input.replace(/\s+/g, '');
}

export function isValidPincode(input: string): boolean {
  return PINCODE_RE.test(normalisePincode(input));
}

/** Round a coordinate to 3 dp (about 100 m) before it leaves the device. */
export function roundCoord(value: number): number {
  return Math.round(value * 1000) / 1000;
}
