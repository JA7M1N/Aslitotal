import { create } from 'zustand';

import type { SharedItem } from './share';

/** The latest shared item, handed from the share handler to the intake screens. */
export const useShareInbox = create<{
  item: SharedItem;
  put: (item: SharedItem) => void;
  take: () => SharedItem;
}>()((set, get) => ({
  item: null,
  put: (item) => set({ item }),
  take: () => {
    const item = get().item;
    set({ item: null });
    return item;
  },
}));
