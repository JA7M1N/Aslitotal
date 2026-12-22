import '@/i18n';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import { useState } from 'react';

import { ReturnNudge } from '@/components/ReturnNudge';

export default function RootLayout() {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: 1 } } }));
  return (
    <QueryClientProvider client={client}>
      <Stack screenOptions={{ headerShown: false }}>
        <Stack.Screen name="contribute" options={{ headerShown: true, title: 'Fee X-ray' }} />
      </Stack>
      <ReturnNudge />
    </QueryClientProvider>
  );
}
