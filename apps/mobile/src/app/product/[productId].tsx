import { useQuery } from '@tanstack/react-query';
import { Stack, useLocalSearchParams } from 'expo-router';
import { ActivityIndicator, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { ProductPrices } from '@/features/product/ProductPrices';
import { createAlert } from '@/features/savings/api';
import { getProduct } from '@/features/xray/api';
import { registerForPush } from '@/lib/push';
import { useSettings } from '@/state/settings';

export default function ProductRoute() {
  const { t } = useTranslation();
  const { productId } = useLocalSearchParams<{ productId: string }>();
  const pincode = useSettings((s) => s.pincode);
  const q = useQuery({
    queryKey: ['product', productId, pincode],
    queryFn: () => getProduct(productId, pincode),
  });
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('xray.shared.title') }} />
      {q.data ? (
        <ProductPrices
          product={q.data}
          onCreateAlert={
            pincode
              ? async (target) => {
                  await createAlert({
                    product_id: productId,
                    pincode,
                    target_price_paise: target,
                  });
                  await registerForPush().catch(() => false);
                }
              : undefined
          }
        />
      ) : (
        <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
          <ActivityIndicator />
        </View>
      )}
    </>
  );
}
