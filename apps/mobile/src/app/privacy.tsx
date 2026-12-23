import { router, Stack } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { PrivacyScreen } from '@/features/privacy/PrivacyScreen';
import { resetDeviceId } from '@/lib/device';
import { clearTokens } from '@/lib/tokens';
import { useCart } from '@/state/cart';
import { useSettings } from '@/state/settings';

export default function PrivacyRoute() {
  const { t } = useTranslation();
  const setAnalyticsConsent = useSettings((s) => s.setAnalyticsConsent);
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('privacy.title') }} />
      <PrivacyScreen
        onAnalyticsChange={setAnalyticsConsent}
        onDeleted={() => {
          useCart.getState().clear();
          useSettings.getState().reset();
          void clearTokens()
            .then(resetDeviceId)
            .finally(() => router.replace('/welcome'));
        }}
      />
    </>
  );
}
