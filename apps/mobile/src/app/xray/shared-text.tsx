import { Stack } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { SharedTextScreen } from '@/features/xray/SharedTextScreen';
import { useShareInbox } from '@/features/xray/inbox';
import { useSettings } from '@/state/settings';

export default function SharedTextRoute() {
  const { t } = useTranslation();
  const pincode = useSettings((s) => s.pincode);
  const [text] = useState(() => {
    const item = useShareInbox.getState().take();
    return item?.kind === 'text' ? item.text : '';
  });
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('xray.shared.title') }} />
      <SharedTextScreen text={text} pincode={pincode} />
    </>
  );
}
