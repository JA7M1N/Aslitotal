/**
 * Google Sign-In: we only ask Google for an ID token that proves who the user is, and
 * exchange it for our own tokens. No platform (Blinkit, Zepto, ...) account is involved.
 */
import { GoogleSignin, isSuccessResponse } from '@react-native-google-signin/google-signin';

import { exchangeGoogleToken } from './api';
import { getGoogleWebClientId } from './config';

let configured = false;

export function googleSignInAvailable(): boolean {
  return getGoogleWebClientId() !== '';
}

/** Returns true when signed in, false when the user cancelled. Throws on failure. */
export async function signInWithGoogle(): Promise<boolean> {
  if (!configured) {
    GoogleSignin.configure({ webClientId: getGoogleWebClientId() });
    configured = true;
  }
  await GoogleSignin.hasPlayServices({ showPlayServicesUpdateDialog: true });
  const res = await GoogleSignin.signIn();
  if (!isSuccessResponse(res)) return false;
  const idToken = res.data.idToken;
  if (!idToken) throw new Error('no ID token');
  await exchangeGoogleToken(idToken);
  return true;
}
