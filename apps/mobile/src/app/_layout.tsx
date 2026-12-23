import '@/i18n';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import { ShareIntentProvider } from 'expo-share-intent';
import { useState } from 'react';

import { ReturnNudge } from '@/components/ReturnNudge';
import { ShareIntentHandler } from '@/features/xray/ShareIntentHandler';
import { initSentry } from '@/lib/sentry';

initSentry();

export default function RootLayout() {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: 1 } } }));
  return (
    <ShareIntentProvider>
      <QueryClientProvider client={client}>
        <Stack screenOptions={{ headerShown: false }} />
        <ShareIntentHandler />
        <ReturnNudge />
      </QueryClientProvider>
    </ShareIntentProvider>
  );
}
