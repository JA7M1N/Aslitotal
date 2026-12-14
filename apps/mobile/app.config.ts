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
    adaptiveIcon: {
      backgroundColor: '#E6F4FE',
      foregroundImage: './assets/images/android-icon-foreground.png',
      backgroundImage: './assets/images/android-icon-background.png',
      monochromeImage: './assets/images/android-icon-monochrome.png',
    },
  },
  web: { favicon: './assets/images/favicon.png' },
  plugins: [
    'expo-router',
    'expo-secure-store',
    // Android 13+ photo picker needs no storage permission; the camera is not used.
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
  },
});
