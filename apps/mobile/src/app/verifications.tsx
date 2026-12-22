import { useQuery } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import { ActivityIndicator, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { myVerifications } from '@/features/verify/api';
import { VerificationsList } from '@/features/verify/VerificationsList';

export default function VerificationsRoute() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ['my-verifications'], queryFn: myVerifications });
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('verify.listTitle') }} />
      {q.data ? (
        <VerificationsList items={q.data} />
      ) : (
        <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
          <ActivityIndicator />
        </View>
      )}
    </>
  );
}
