import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ScreenshotIntake } from '@/features/xray/ScreenshotIntake';
import { useShareInbox } from '@/features/xray/inbox';
import { useSettings } from '@/state/settings';

export default function IntakeRoute() {
  const { t } = useTranslation();
  const pincode = useSettings((s) => s.pincode);
  const { quoteId } = useLocalSearchParams<{ quoteId?: string }>();
  // A screenshot shared from another app arrives through the inbox; otherwise pick one.
  const [initial] = useState(() => {
    const item = useShareInbox.getState().take();
    return item?.kind === 'image' ? item.uri : null;
  });
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('xray.title') }} />
      <ScreenshotIntake
        pincode={pincode}
        initialUri={initial}
        quoteId={quoteId ?? null}
        onSubmitted={(id) =>
          quoteId
            ? router.replace({ pathname: '/verify/thanks', params: { verificationId: id } })
            : router.replace({ pathname: '/xray/[verificationId]', params: { verificationId: id } })
        }
      />
    </>
  );
}
