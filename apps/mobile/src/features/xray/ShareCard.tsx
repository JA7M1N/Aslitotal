import { type ComponentRef, forwardRef } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

export type ShareCardRef = ComponentRef<typeof View>;

type Props = { fees: string; avoidable: string; items: string[] };

/** The image people share. No item names unless the user opted in; no address, no order id. */
export const ShareCard = forwardRef<ShareCardRef, Props>(function ShareCard(
  { fees, avoidable, items },
  ref,
) {
  const { t } = useTranslation();
  return (
    <View ref={ref} collapsable={false} style={styles.card} testID="share-card">
      <Text style={styles.brand}>AsliTotal Fee X-ray</Text>
      <Text style={styles.big}>{t('xray.card.paid', { fees })}</Text>
      <Text style={styles.line}>{t('xray.card.avoidable', { avoidable })}</Text>
      {items.map((i) => (
        <Text key={i} style={styles.item}>
          • {i}
        </Text>
      ))}
      <Text style={styles.foot}>{t('common.notAffiliated')}</Text>
    </View>
  );
});

const styles = StyleSheet.create({
  card: { backgroundColor: '#0B3D91', padding: 20, borderRadius: 16, gap: 6 },
  brand: { color: '#CFE0FF', fontSize: 13, fontWeight: '600' },
  big: { color: '#fff', fontSize: 22, fontWeight: '700' },
  line: { color: '#fff', fontSize: 16 },
  item: { color: '#E6EEFF', fontSize: 13 },
  foot: { color: '#CFE0FF', fontSize: 11, marginTop: 8 },
});
