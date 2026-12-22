import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import { persistStorage } from './storage';

export const RETURN_NUDGE_WINDOW_MS = 2 * 60 * 60 * 1000;

type ActivityState = {
  lastClickOutAt: number | null;
  lastClickPlatform: string | null;
  lastClickQuoteId: string | null;
  nudgeHandledAt: number | null;
  recordClickOut: (platform: string, quoteId?: string | null, at?: number) => void;
  handleNudge: (at?: number) => void;
};

export const useActivity = create<ActivityState>()(
  persist(
    (set) => ({
      lastClickOutAt: null,
      lastClickPlatform: null,
      lastClickQuoteId: null,
      nudgeHandledAt: null,
      recordClickOut: (platform, quoteId = null, at = Date.now()) =>
        set({ lastClickOutAt: at, lastClickPlatform: platform, lastClickQuoteId: quoteId }),
      handleNudge: (at = Date.now()) => set({ nudgeHandledAt: at }),
    }),
    { name: 'asli.activity', storage: persistStorage },
  ),
);

/** Show "Ordered? Verify your total" when coming back within 2 h of a click-out, once. */
export function shouldShowReturnNudge(
  lastClickOutAt: number | null,
  nudgeHandledAt: number | null,
  now: number,
): boolean {
  if (lastClickOutAt == null) return false;
  if (now - lastClickOutAt > RETURN_NUDGE_WINDOW_MS || now < lastClickOutAt) return false;
  return nudgeHandledAt == null || nudgeHandledAt < lastClickOutAt;
}
