// Browser error reporting, only when NEXT_PUBLIC_SENTRY_DSN was set at build time.
import * as Sentry from "@sentry/nextjs";

import { scrubEvent } from "@/lib/scrub";

const dsn = process.env.NEXT_PUBLIC_SENTRY_DSN;

if (dsn) {
  Sentry.init({
    dsn,
    release: process.env.NEXT_PUBLIC_RELEASE,
    tracesSampleRate: 0.05,
    beforeSend: (event) => scrubEvent(event),
  });
}

export const onRouterTransitionStart = dsn ? Sentry.captureRouterTransitionStart : undefined;
