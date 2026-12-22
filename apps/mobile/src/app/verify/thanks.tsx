import { useQuery } from '@tanstack/react-query';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { verificationImpact } from '@/features/verify/api';
import { ThanksScreen } from '@/features/verify/ThanksScreen';

export default function ThanksRoute() {
  const { t } = useTranslation();
  const { verificationId } = useLocalSearchParams<{ verificationId: string }>();
  const impact = useQuery({
    queryKey: ['impact', verificationId],
    queryFn: () => verificationImpact(verificationId),
  });
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('verify.title') }} />
      <ThanksScreen
        peopleHelped={impact.data?.people_helped ?? null}
        onSeeXray={() =>
          router.replace({ pathname: '/xray/[verificationId]', params: { verificationId } })
        }
      />
    </>
  );
}
