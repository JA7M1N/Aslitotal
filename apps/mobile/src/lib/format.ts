import { rupees } from './money';

/** "₹412–₹447", or "₹412" when the range is a single value. */
export function formatRange(min: number, max: number): string {
  return min === max ? rupees(min) : `${rupees(min)}–${rupees(max)}`;
}

export type ConfidenceLevel = 'high' | 'medium' | 'low';

export function confidenceLevel(c: number): ConfidenceLevel {
  if (c >= 0.8) return 'high';
  if (c >= 0.6) return 'medium';
  return 'low';
}

/** Minutes since `iso` (never negative), or null without a time. */
export function minutesAgo(iso: string | null | undefined, now: Date): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return null;
  return Math.max(0, Math.floor((now.getTime() - t) / 60000));
}

/** "11:12 PM" in IST, whatever the device time zone is. */
export function istClock(now: Date): string {
  const m = (now.getUTCHours() * 60 + now.getUTCMinutes() + 330) % 1440;
  const h24 = Math.floor(m / 60);
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  return `${h12}:${String(m % 60).padStart(2, '0')} ${h24 < 12 ? 'AM' : 'PM'}`;
}

export function istHour(now: Date): number {
  return Math.floor(((now.getUTCHours() * 60 + now.getUTCMinutes() + 330) % 1440) / 60);
}

/** Late-night fees typically start at 23:00; warn from 22:00 until 06:00. */
export function lateNightLikely(now: Date): boolean {
  const h = istHour(now);
  return h >= 22 || h < 6;
}
