import { useEffect, useState } from 'react';

import { useCart } from './cart';
import { useSettings } from './settings';

/** True once persisted settings and cart have loaded from storage. */
export function useHydrated(): boolean {
  const [done, setDone] = useState(
    () => useSettings.persist.hasHydrated() && useCart.persist.hasHydrated(),
  );
  useEffect(() => {
    if (done) return;
    const check = () => setDone(useSettings.persist.hasHydrated() && useCart.persist.hasHydrated());
    const unsubs = [
      useSettings.persist.onFinishHydration(check),
      useCart.persist.onFinishHydration(check),
    ];
    check();
    return () => unsubs.forEach((u) => u());
  }, [done]);
  return done;
}
