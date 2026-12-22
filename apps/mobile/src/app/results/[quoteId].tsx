import { useQuery } from '@tanstack/react-query';
import { Stack, useLocalSearchParams } from 'expo-router';
import { ActivityIndicator, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { ResultsScreen } from '@/features/compare/ResultsScreen';
import { getQuote } from '@/lib/api';

export default function ResultsRoute() {
  const { t } = useTranslation();
  const { quoteId } = useLocalSearchParams<{ quoteId: string }>();
  const q = useQuery({ queryKey: ['quote', quoteId], queryFn: () => getQuote(quoteId) });
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('results.title') }} />
      {q.data ? (
        <ResultsScreen quote={q.data} />
      ) : (
        <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
          {q.isError ? <Text>{t('cart.compareFailed')}</Text> : <ActivityIndicator />}
        </View>
      )}
    </>
  );
}
