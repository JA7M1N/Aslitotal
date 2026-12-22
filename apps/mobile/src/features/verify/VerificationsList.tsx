import { FlatList, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { colors } from '@/components/theme';
import { platformName } from '@/features/compare/logic';
import { rupees } from '@/lib/money';

import type { MyVerification } from './api';

export function verificationLine(v: MyVerification, t: (k: string, o?: object) => string): string {
  if (v.status === 'pending') return t('verify.status.pending');
  if (v.status === 'rejected') return t('verify.status.rejected');
  if (v.error_paise == null) {
    return v.quote_link === 'unlinked' ? t('verify.status.unlinked') : t('verify.status.parsed');
  }
  const off = Math.abs(v.error_paise);
  if (off <= 1000) return t('verify.status.close', { amount: rupees(off) });
  return v.error_paise > 0
    ? t('verify.status.higher', { amount: rupees(off) })
    : t('verify.status.lower', { amount: rupees(off) });
}

export function VerificationsList({ items }: { items: MyVerification[] }) {
  const { t } = useTranslation();
  const tf = t as unknown as (k: string, o?: object) => string;
  if (items.length === 0) {
    return (
      <Text style={[styles.muted, styles.empty]} testID="no-verifications">
        {t('verify.none')}
      </Text>
    );
  }
  return (
    <FlatList
      data={items}
      keyExtractor={(v) => v.verification_id}
      contentContainerStyle={styles.list}
      renderItem={({ item }) => (
        <View style={styles.row} testID={`verification-${item.verification_id}`}>
          <View style={styles.flex}>
            <Text style={styles.body}>
              {item.platform_id ? platformName(item.platform_id) : t('verify.unknownApp')}
              {item.actual_total_paise != null ? ` · ${rupees(item.actual_total_paise)}` : ''}
            </Text>
            <Text style={styles.muted}>{verificationLine(item, tf)}</Text>
          </View>
          <Text style={styles.muted}>{new Date(item.created_at).toLocaleDateString('en-IN')}</Text>
        </View>
      )}
    />
  );
}

const styles = StyleSheet.create({
  list: { padding: 16, gap: 10 },
  row: {
    flexDirection: 'row',
    gap: 8,
    padding: 12,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
  },
  flex: { flex: 1, gap: 2 },
  body: { fontSize: 15, color: colors.text },
  muted: { fontSize: 13, color: colors.muted },
  empty: { padding: 24 },
});
