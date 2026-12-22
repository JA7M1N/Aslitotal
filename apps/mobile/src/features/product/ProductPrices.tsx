import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';
import { platformName } from '@/features/compare/logic';
import type { ProductDetail } from '@/features/xray/api';
import { AlertForm } from '@/features/savings/AlertForm';
import { rupees } from '@/lib/money';

/** One product's price on each platform for the user's pincode, cheapest first. */
export function ProductPrices({
  product,
  sharedPricePaise,
  onCreateAlert,
}: {
  product: ProductDetail;
  sharedPricePaise?: number | null;
  onCreateAlert?: (targetPaise: number) => Promise<void>;
}) {
  const { t } = useTranslation();
  const rows = [...product.platform_prices].sort(
    (a, b) => Number(!a.in_stock) - Number(!b.in_stock) || a.price_paise - b.price_paise,
  );
  return (
    <View style={styles.container}>
      <Text style={styles.title} accessibilityRole="header">
        {[product.brand, product.name, product.variant, `${product.net_qty} ${product.unit}`]
          .filter(Boolean)
          .join(' ')}
      </Text>
      {sharedPricePaise ? (
        <Text style={styles.muted}>
          {t('xray.shared.seen', { price: rupees(sharedPricePaise) })}
        </Text>
      ) : null}
      {rows.length === 0 ? <Text style={styles.muted}>{t('xray.shared.noPrices')}</Text> : null}
      {rows.map((r) => (
        <View key={r.listing_id} style={styles.row} testID={`price-${r.platform_id}`}>
          <Text style={styles.body}>{platformName(r.platform_id)}</Text>
          <Text style={[styles.body, !r.in_stock && styles.muted]}>
            {r.in_stock ? rupees(r.price_paise) : t('xray.shared.outOfStock')}
          </Text>
        </View>
      ))}
      {onCreateAlert ? (
        <AlertForm
          onCreate={onCreateAlert}
          suggestedPaise={rows.find((r) => r.in_stock)?.price_paise}
        />
      ) : null}
      <NotAffiliated />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { padding: 20, gap: 10 },
  title: { fontSize: 20, fontWeight: '700', color: colors.text },
  row: { flexDirection: 'row', justifyContent: 'space-between' },
  body: { fontSize: 16, color: colors.text },
  muted: { fontSize: 14, color: colors.muted },
});
