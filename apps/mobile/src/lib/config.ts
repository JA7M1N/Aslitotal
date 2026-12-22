import Constants from 'expo-constants';

type Extra = { apiBaseUrl?: string; googleWebClientId?: string };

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
