import { useQueryClient } from '@tanstack/react-query';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { joinHousehold } from '@/features/savings/api';

/** aslitotal://join?token=… from a household invite link. */
export default function JoinRoute() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { token } = useLocalSearchParams<{ token?: string }>();
  const [error, setError] = useState<string | null>(token ? null : t('savings.inviteInvalid'));

  useEffect(() => {
    if (!token) return;
    joinHousehold(token)
      .then(() => {
        void qc.invalidateQueries();
        router.replace('/savings');
      })
      .catch(() => setError(t('savings.inviteInvalid')));
  }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24 }}>
      <Stack.Screen options={{ headerShown: true, title: t('savings.household') }} />
      {error ? <Text testID="join-error">{error}</Text> : <ActivityIndicator />}
    </View>
  );
}
