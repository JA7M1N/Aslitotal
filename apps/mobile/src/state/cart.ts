import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import { track } from '@/lib/analytics';

import { persistStorage } from './storage';

export const MAX_QTY = 20;

export type CartItem = { productId: string; title: string; qty: number };

export type Rain = 'yes' | 'no' | 'unknown';

export type CartState = {
  items: CartItem[];
  rain: Rain;
  savedCartId: string | null;
  isRegular: boolean;
  setRain: (rain: Rain) => void;
  setRegular: (isRegular: boolean, savedCartId: string | null) => void;
  add: (productId: string, title: string) => void;
  setQty: (productId: string, qty: number) => void;
  clear: () => void;
};

export const useCart = create<CartState>()(
  persist(
    (set) => ({
      items: [],
      rain: 'unknown',
      savedCartId: null,
      isRegular: false,
      setRain: (rain) => set({ rain }),
      setRegular: (isRegular, savedCartId) => set({ isRegular, savedCartId }),
      add: (productId, title) => {
        track('item_added', { source: 'search' });
        set((s) =>
          s.items.some((i) => i.productId === productId)
            ? {
                items: s.items.map((i) =>
                  i.productId === productId ? { ...i, qty: Math.min(MAX_QTY, i.qty + 1) } : i,
                ),
              }
            : { items: [...s.items, { productId, title, qty: 1 }] },
        );
      },
      setQty: (productId, qty) =>
        set((s) => ({
          items:
            qty <= 0
              ? s.items.filter((i) => i.productId !== productId)
              : s.items.map((i) =>
                  i.productId === productId ? { ...i, qty: Math.min(MAX_QTY, qty) } : i,
                ),
        })),
      clear: () => set({ items: [], savedCartId: null, isRegular: false }),
    }),
    { name: 'asli.cart', storage: persistStorage },
  ),
);

export function cartCount(items: CartItem[]): number {
  return items.reduce((n, i) => n + i.qty, 0);
}
