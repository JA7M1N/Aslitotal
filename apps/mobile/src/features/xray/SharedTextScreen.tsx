import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useEffect } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { colors } from '@/components/theme';
import { ProductPrices } from '@/features/product/ProductPrices';
import { track } from '@/lib/analytics';

import { getProduct, sharedText } from './api';

/** A product link/text shared from another app: match it and show prices across apps. */
export function SharedTextScreen({ text, pincode }: { text: string; pincode: string | null }) {
  const { t } = useTranslation();
  const match = useQuery({
    queryKey: ['shared-text', text, pincode],
    queryFn: () => sharedText(text, pincode),
  });
  const productId = match.data?.product_id ?? null;
  const product = useQuery({
    queryKey: ['product', productId, pincode],
    queryFn: () => getProduct(productId as string, pincode),
    enabled: !!productId,
  });

  useEffect(() => {
    if (match.data) track('shared_text_received', { matched: !!match.data.product_id });
  }, [match.data]);

  if (match.isPending || (productId && product.isPending)) {
    return (
      <View style={styles.center}>
        <ActivityIndicator />
      </View>
    );
  }
  if (product.data) {
    return <ProductPrices product={product.data} sharedPricePaise={match.data?.price_paise} />;
  }
  const candidates = match.data?.candidates ?? [];
  return (
    <View style={styles.container}>
      <Text style={styles.body} testID="shared-not-found">
        {t('xray.shared.notFound')}
      </Text>
      {candidates.length > 0 ? <Text style={styles.muted}>{t('xray.shared.pickOne')}</Text> : null}
      {candidates.map((c) => (
        <Pressable
          key={c.product_id}
          accessibilityRole="button"
          testID={`candidate-${c.product_id}`}
          onPress={() =>
            router.push({ pathname: '/product/[productId]', params: { productId: c.product_id } })
          }
          style={styles.candidate}
        >
          <Text style={styles.body}>{c.title}</Text>
        </Pressable>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { padding: 20, gap: 10 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  body: { fontSize: 16, color: colors.text },
  muted: { fontSize: 14, color: colors.muted },
  candidate: { padding: 12, borderWidth: 1, borderColor: colors.border, borderRadius: 10 },
});
