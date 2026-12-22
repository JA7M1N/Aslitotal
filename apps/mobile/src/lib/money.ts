/** Paise to "₹12" or "₹12.50" (2 dp only when not a whole rupee). */
export function rupees(paise: number): string {
  const r = paise / 100;
  return Number.isInteger(r) ? `₹${r.toLocaleString('en-IN')}` : `₹${r.toFixed(2)}`;
}
