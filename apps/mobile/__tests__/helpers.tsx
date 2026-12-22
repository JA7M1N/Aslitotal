import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactElement } from 'react';

export function withQuery(ui: ReactElement): ReactElement {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

export const SAMPLE_PINCODE = {
  pincode: '560034',
  city: 'Bengaluru',
  state: 'Karnataka',
  cluster_id: 'tdr1w',
  platforms: [
    { platform_id: 'zepto', status: 'serviceable', observed_at: null, source: null },
    { platform_id: 'blinkit', status: 'unknown', observed_at: null, source: null },
    { platform_id: 'dmart_ready', status: 'unserviceable', observed_at: null, source: null },
  ],
} as const;
