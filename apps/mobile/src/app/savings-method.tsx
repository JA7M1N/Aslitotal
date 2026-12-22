import { Stack } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { MethodScreen } from '@/features/savings/MethodScreen';

export default function SavingsMethodRoute() {
  const { t } = useTranslation();
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('savings.how') }} />
      <MethodScreen />
    </>
  );
}
