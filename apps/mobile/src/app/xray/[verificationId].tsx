import { useQuery } from '@tanstack/react-query';
import { Stack, useLocalSearchParams } from 'expo-router';
import { useEffect } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { waitForXray } from '@/features/xray/api';
import { XrayScreen } from '@/features/xray/XrayScreen';
import { track } from '@/lib/analytics';

export default function XrayRoute() {
  const { t } = useTranslation();
  const { verificationId } = useLocalSearchParams<{ verificationId: string }>();
  const q = useQuery({
    queryKey: ['xray', verificationId],
    queryFn: () => waitForXray(verificationId),
    staleTime: Infinity,
  });
  useEffect(() => {
    if (!q.data) return;
    track('xray_viewed', { status: q.data.status, fees: q.data.fee_explanations.length });
    if (q.data.status !== 'pending')
      track('xray_completed', { status: q.data.status, fees: q.data.fee_explanations.length });
  }, [q.data]);
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('xray.title') }} />
      {q.data && q.data.status !== 'pending' ? (
        <XrayScreen xray={q.data} />
      ) : (
        <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12 }}>
          {q.isError ? (
            <Text>{t('xray.sendFailed')}</Text>
          ) : (
            <>
              <ActivityIndicator />
              <Text>{t('xray.waiting')}</Text>
            </>
          )}
        </View>
      )}
    </>
  );
}
