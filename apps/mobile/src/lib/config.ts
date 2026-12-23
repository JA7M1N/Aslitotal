import Constants from 'expo-constants';

type Extra = {
  apiBaseUrl?: string;
  googleWebClientId?: string;
  posthogKey?: string;
  posthogHost?: string;
  webBaseUrl?: string;
  sentryDsn?: string;
};

function extra(): Extra {
  return (Constants.expoConfig?.extra as Extra | undefined) ?? {};
}

export function getApiBaseUrl(): string {
  return extra().apiBaseUrl ?? 'http://10.0.2.2:8000';
}

/** OAuth web client id used to request a Google ID token (empty: sign-in hidden). */
export function getGoogleWebClientId(): string {
  return extra().googleWebClientId ?? '';
}

/** PostHog project key and host; an empty key disables sending. */
export function getPosthog(): { key: string; host: string } {
  const e = extra();
  return { key: e.posthogKey ?? '', host: e.posthogHost ?? 'https://eu.i.posthog.com' };
}

/** Public website (legal pages, fee index). */
export function getWebBaseUrl(): string {
  return extra().webBaseUrl ?? 'https://aslitotal.example';
}

/** Sentry DSN for crash reports; empty disables Sentry entirely. */
export function getSentryDsn(): string {
  return extra().sentryDsn ?? '';
}
