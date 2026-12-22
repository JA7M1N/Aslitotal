import { Redirect } from 'expo-router';

/** Old entry point; the screenshot flow now lives in the X-ray intake. */
export default function Contribute() {
  return <Redirect href="/xray/intake" />;
}
