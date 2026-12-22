import { useShareIntentContext } from 'expo-share-intent';
import { router } from 'expo-router';
import { useEffect } from 'react';

import { classifyShare } from './share';
import { useShareInbox } from './inbox';

/** Routes incoming shares: images to the X-ray intake, text to product lookup. */
export function ShareIntentHandler() {
  const { hasShareIntent, shareIntent, resetShareIntent } = useShareIntentContext();
  const put = useShareInbox((s) => s.put);

  useEffect(() => {
    if (!hasShareIntent) return;
    const item = classifyShare(shareIntent);
    resetShareIntent();
    if (!item) return;
    put(item);
    router.push(item.kind === 'image' ? '/xray/intake' : '/xray/shared-text');
  }, [hasShareIntent, shareIntent, resetShareIntent, put]);

  return null;
}
