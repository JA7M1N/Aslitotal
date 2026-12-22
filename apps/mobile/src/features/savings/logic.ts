import { rupees } from '@/lib/money';

import type { SavingsMonth } from './api';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function monthLabel(month: string): string {
  const [y, m] = month.split('-');
  return `${MONTHS[Number(m) - 1] ?? m} ${y}`;
}

/** Bars for the fee trend chart: oldest first, heights 0..1 of the largest month. */
export function feeTrend(
  months: SavingsMonth[],
): { month: string; fees: number; height: number }[] {
  const ordered = [...months].sort((a, b) => a.month.localeCompare(b.month));
  const max = Math.max(1, ...ordered.map((m) => m.fees_paid_paise));
  return ordered.map((m) => ({
    month: m.month,
    fees: m.fees_paid_paise,
    height: m.fees_paid_paise / max,
  }));
}

/** Share card lines: amounts only, never item names or addresses. */
export function savingsShareLines(m: SavingsMonth): string[] {
  return [
    `${monthLabel(m.month)}`,
    `Fees paid: ${rupees(m.fees_paid_paise)}`,
    `Avoidable: ${rupees(m.avoidable_fees_paise)}`,
    `Saved: ${rupees(m.savings_paise)}`,
  ];
}

export function rupeesInputToPaise(text: string): number | null {
  const v = Number(text.replace(/[₹,\s]/g, ''));
  if (!Number.isFinite(v) || v <= 0 || v > 100000) return null;
  return Math.round(v * 100);
}
