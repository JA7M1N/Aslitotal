import * as Sentry from '@sentry/react-native';

import { getSentryDsn } from '@/lib/config';
import { scrubEvent } from '@/lib/scrub';

let started = false;

/** Starts crash reporting only when a DSN was configured at build time. */
export function initSentry(dsn: string = getSentryDsn()): boolean {
  if (!dsn || started) return started;
  Sentry.init({
    dsn,
    sendDefaultPii: false,
    tracesSampleRate: 0.05,
    // No screenshots or view hierarchy: screens can show carts, addresses and pincodes.
    attachScreenshot: false,
    attachViewHierarchy: false,
    beforeSend: (event) => scrubEvent(event),
    beforeBreadcrumb: (crumb) => scrubEvent(crumb),
  });
  started = true;
  return true;
}
