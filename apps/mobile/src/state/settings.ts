import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import type { Membership } from '@/lib/api';

import { persistStorage } from './storage';

export type SettingsState = {
  onboarded: boolean;
  pincode: string | null;
  city: string | null;
  memberships: Membership[];
  membershipsUnknown: boolean; // the user chose "Not sure"
  /** The `analytics` consent. Off until the user turns it on; nothing is sent while off. */
  analyticsConsent: boolean;
  /** Random id for analytics only (not the device id, not the user id). */
  analyticsId: string | null;
  setLocation: (pincode: string, city: string) => void;
  setMemberships: (memberships: Membership[], unknown: boolean) => void;
  completeOnboarding: () => void;
  setAnalyticsConsent: (granted: boolean) => void;
  reset: () => void;
};

const initial = {
  onboarded: false,
  pincode: null,
  city: null,
  memberships: [] as Membership[],
  membershipsUnknown: false,
  analyticsConsent: false,
  analyticsId: null as string | null,
};

function randomId(): string {
  const hex = '0123456789abcdef';
  let out = '';
  for (let i = 0; i < 32; i++) out += hex[Math.floor(Math.random() * 16)];
  return out;
}

export const useSettings = create<SettingsState>()(
  persist(
    (set) => ({
      ...initial,
      setLocation: (pincode, city) => set({ pincode, city }),
      setMemberships: (memberships, unknown) => set({ memberships, membershipsUnknown: unknown }),
      completeOnboarding: () => set({ onboarded: true }),
      // A fresh id on every opt-in, so withdrawing and re-granting can't be linked.
      setAnalyticsConsent: (granted) =>
        set({ analyticsConsent: granted, analyticsId: granted ? randomId() : null }),
      reset: () => set(initial),
    }),
    { name: 'asli.settings', storage: persistStorage },
  ),
);
