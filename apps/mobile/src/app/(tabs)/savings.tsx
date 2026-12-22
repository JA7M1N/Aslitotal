import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as Sharing from 'expo-sharing';
import { router } from 'expo-router';
import { ActivityIndicator, Share, Text, View } from 'react-native';
import { captureRef } from 'react-native-view-shot';
import { useTranslation } from 'react-i18next';

import {
  createHousehold,
  deleteAlert,
  getSavings,
  inviteToHousehold,
  listAlerts,
  myHousehold,
} from '@/features/savings/api';
import { SavingsScreen } from '@/features/savings/SavingsScreen';

export default function SavingsTab() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const savings = useQuery({ queryKey: ['savings'], queryFn: () => getSavings(6) });
  const household = useQuery({ queryKey: ['household'], queryFn: myHousehold });
  const alerts = useQuery({ queryKey: ['alerts'], queryFn: listAlerts });
  const create = useMutation({
    mutationFn: () => createHousehold(t('savings.defaultHousehold')),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['household'] }),
  });
  const remove = useMutation({
    mutationFn: deleteAlert,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['alerts'] }),
  });

  if (!savings.data) {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
        {savings.isError ? <Text>{t('savings.loadFailed')}</Text> : <ActivityIndicator />}
      </View>
    );
  }
  return (
    <SavingsScreen
      savings={savings.data}
      household={household.data ?? null}
      alerts={alerts.data ?? []}
      onShare={async (card) => {
        const uri = await captureRef(card, { format: 'png', quality: 1, result: 'tmpfile' });
        if (await Sharing.isAvailableAsync())
          await Sharing.shareAsync(uri, { mimeType: 'image/png' });
      }}
      onCreateHousehold={() => create.mutate()}
      onInvite={async (id) => {
        const inv = await inviteToHousehold(id);
        await Share.share({ message: t('savings.inviteMessage', { url: inv.url }) });
      }}
      onDeleteAlert={(id) => remove.mutate(id)}
      onHowWeCalculate={() => router.push('/savings-method')}
    />
  );
}
