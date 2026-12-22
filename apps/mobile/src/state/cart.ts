import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import { persistStorage } from './storage';

export const MAX_QTY = 20;

export type CartItem = { productId: string; title: string; qty: number };

export type CartState = {
  items: CartItem[];
  add: (productId: string, title: string) => void;
  setQty: (productId: string, qty: number) => void;
  clear: () => void;
};

export const useCart = create<CartState>()(
  persist(
    (set) => ({
      items: [],
      add: (productId, title) =>
        set((s) =>
          s.items.some((i) => i.productId === productId)
            ? {
                items: s.items.map((i) =>
                  i.productId === productId ? { ...i, qty: Math.min(MAX_QTY, i.qty + 1) } : i,
                ),
              }
            : { items: [...s.items, { productId, title, qty: 1 }] },
        ),
      setQty: (productId, qty) =>
        set((s) => ({
          items:
            qty <= 0
              ? s.items.filter((i) => i.productId !== productId)
              : s.items.map((i) =>
                  i.productId === productId ? { ...i, qty: Math.min(MAX_QTY, qty) } : i,
                ),
        })),
      clear: () => set({ items: [] }),
    }),
    { name: 'asli.cart', storage: persistStorage },
  ),
);

export function cartCount(items: CartItem[]): number {
  return items.reduce((n, i) => n + i.qty, 0);
}
