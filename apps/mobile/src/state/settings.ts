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
  setLocation: (pincode: string, city: string) => void;
  setMemberships: (memberships: Membership[], unknown: boolean) => void;
  completeOnboarding: () => void;
  reset: () => void;
};

const initial = {
  onboarded: false,
  pincode: null,
  city: null,
  memberships: [] as Membership[],
  membershipsUnknown: false,
};

export const useSettings = create<SettingsState>()(
  persist(
    (set) => ({
      ...initial,
      setLocation: (pincode, city) => set({ pincode, city }),
      setMemberships: (memberships, unknown) => set({ memberships, membershipsUnknown: unknown }),
      completeOnboarding: () => set({ onboarded: true }),
      reset: () => set(initial),
    }),
    { name: 'asli.settings', storage: persistStorage },
  ),
);
