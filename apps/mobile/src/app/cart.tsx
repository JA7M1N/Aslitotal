import { useQueryClient } from '@tanstack/react-query';
import { router, Stack } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { CartScreen } from '@/features/cart/CartScreen';
import { useSettings } from '@/state/settings';

export default function CartRoute() {
  const { t } = useTranslation();
  const pincode = useSettings((s) => s.pincode);
  const qc = useQueryClient();
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: t('cart.title') }} />
      <CartScreen
        pincode={pincode}
        onResult={(quote) => {
          qc.setQueryData(['quote', quote.quote_id], quote);
          router.push({ pathname: '/results/[quoteId]', params: { quoteId: quote.quote_id } });
        }}
      />
    </>
  );
}
