import type { ConfigContext, ExpoConfig } from 'expo/config';

export default ({ config }: ConfigContext): ExpoConfig => ({
  ...config,
  name: 'AsliTotal',
  slug: 'aslitotal',
  version: '0.1.0',
  orientation: 'portrait',
  icon: './assets/images/icon.png',
  scheme: 'aslitotal',
  userInterfaceStyle: 'automatic',
  android: {
    package: 'in.aslitotal.app',
    // Keep the manifest to what the Data safety sheet declares (docs/store/data-safety.md).
    blockedPermissions: [
      'android.permission.ACCESS_BACKGROUND_LOCATION',
      'android.permission.CAMERA',
      'android.permission.RECORD_AUDIO',
      'android.permission.READ_EXTERNAL_STORAGE',
      'android.permission.WRITE_EXTERNAL_STORAGE',
      'android.permission.READ_MEDIA_IMAGES',
      'android.permission.READ_MEDIA_VIDEO',
      'android.permission.READ_MEDIA_AUDIO',
      'android.permission.SYSTEM_ALERT_WINDOW',
    ],
    adaptiveIcon: {
      backgroundColor: '#E6F4FE',
      foregroundImage: './assets/images/android-icon-foreground.png',
      backgroundImage: './assets/images/android-icon-background.png',
      monochromeImage: './assets/images/android-icon-monochrome.png',
    },
  },
  web: { favicon: './assets/images/favicon.png' },
  // Android versionCode is managed remotely by EAS (eas.json: appVersionSource "remote").
  runtimeVersion: { policy: 'appVersion' },
  plugins: [
    'expo-router',
    [
      'expo-build-properties',
      {
        android: {
          // R8 code shrinking + resource shrinking for release builds.
          enableMinifyInReleaseBuilds: true,
          enableShrinkResourcesInReleaseBuilds: true,
          extraProguardRules: '-keep class io.sentry.** { *; }',
        },
      },
    ],
    // Uploads source maps only when SENTRY_AUTH_TOKEN is set in the EAS build environment.
    ['@sentry/react-native/expo', { organization: process.env.SENTRY_ORG, project: process.env.SENTRY_PROJECT }],
    'expo-secure-store',
    'expo-localization',
    '@react-native-google-signin/google-signin',
    [
      'expo-location',
      {
        // Foreground only, used once during setup to find the pincode.
        locationWhenInUsePermission: 'AsliTotal uses your location once to find your pincode.',
        isAndroidBackgroundLocationEnabled: false,
      },
    ],
    // Android 13+ photo picker needs no storage permission; the camera is not used.
    // Share sheet intake: one image (checkout screenshot) or text/links. No other app is automated.
    ['expo-share-intent', { androidIntentFilters: ['text/*', 'image/*'], disableIOS: true }],
    ['expo-notifications', { defaultChannel: 'alerts' }],
    ['expo-image-picker', { cameraPermission: false, microphonePermission: false }],
    [
      'expo-splash-screen',
      { backgroundColor: '#208AEF', image: './assets/images/splash-icon.png', imageWidth: 76 },
    ],
  ],
  experiments: { typedRoutes: true },
  extra: {
    // Android emulator reaches the host machine at 10.0.2.2.
    apiBaseUrl: process.env.API_BASE_URL ?? 'http://10.0.2.2:8000',
    // OAuth *web* client id; the Android client (package + SHA-1) must exist in the same project.
    googleWebClientId: process.env.GOOGLE_WEB_CLIENT_ID ?? '',
    // PostHog project key (public). Empty: analytics events stay on the device.
    posthogKey: process.env.POSTHOG_KEY ?? '',
    posthogHost: process.env.POSTHOG_HOST ?? 'https://eu.i.posthog.com',
    // Public website for legal pages (privacy, terms, disclosures).
    webBaseUrl: process.env.WEB_BASE_URL ?? 'https://aslitotal.example',
    // Crash reporting. Empty: Sentry is never initialised.
    sentryDsn: process.env.SENTRY_DSN ?? '',
    eas: process.env.EAS_PROJECT_ID ? { projectId: process.env.EAS_PROJECT_ID } : undefined,
  },
});
