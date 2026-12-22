import { type ComponentRef, useRef } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';
import { rupees } from '@/lib/money';

import type { Household, PriceAlert, Savings } from './api';
import { feeTrend, monthLabel, savingsShareLines } from './logic';

type CardRef = ComponentRef<typeof View>;

type Props = {
  savings: Savings;
  household: Household | null;
  alerts: PriceAlert[];
  alertTitles?: Record<string, string>;
  onShare: (card: CardRef) => void;
  onCreateHousehold: () => void;
  onInvite: (householdId: string) => void;
  onDeleteAlert: (alertId: string) => void;
  onHowWeCalculate: () => void;
};

export function SavingsScreen({
  savings,
  household,
  alerts,
  alertTitles = {},
  onShare,
  onCreateHousehold,
  onInvite,
  onDeleteAlert,
  onHowWeCalculate,
}: Props) {
  const { t } = useTranslation();
  const card = useRef<CardRef>(null);
  const latest = savings.months[0] ?? null;
  const bars = feeTrend(savings.months);

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text style={styles.title} accessibilityRole="header">
        {savings.scope === 'household' && savings.household
          ? t('savings.householdTitle', { name: savings.household.name })
          : t('savings.title')}
      </Text>

      {latest === null ? (
        <Text style={styles.muted} testID="savings-empty">
          {t('savings.empty')}
        </Text>
      ) : (
        <>
          {savings.months.map((m) => (
            <View key={m.month} style={styles.card} testID={`month-${m.month}`}>
              <Text style={styles.cardTitle}>{monthLabel(m.month)}</Text>
              <View style={styles.row}>
                <Stat label={t('savings.feesPaid')} value={rupees(m.fees_paid_paise)} />
                <Stat label={t('savings.avoidable')} value={rupees(m.avoidable_fees_paise)} />
                <Stat label={t('savings.saved')} value={rupees(m.savings_paise)} good />
              </View>
              <Text style={styles.muted}>
                {t('savings.checkouts', { count: m.checkouts })}
                {m.top_fee_types.length
                  ? ` · ${t('savings.topFees')}: ${m.top_fee_types
                      .map(
                        (f) =>
                          `${t(`savings.fee.${f.fee_type}`, { defaultValue: f.fee_type })} ${rupees(f.amount_paise)}`,
                      )
                      .join(', ')}`
                  : ''}
              </Text>
            </View>
          ))}

          <Text style={styles.section}>{t('savings.trend')}</Text>
          <View style={styles.chart} testID="fee-trend" accessibilityLabel={t('savings.trend')}>
            {bars.map((b) => (
              <View key={b.month} style={styles.barCol}>
                <View style={[styles.bar, { height: Math.max(4, b.height * 100) }]} />
                <Text style={styles.barLabel}>{monthLabel(b.month).slice(0, 3)}</Text>
              </View>
            ))}
          </View>

          <Text style={styles.section}>{t('savings.shareTitle')}</Text>
          <View ref={card} collapsable={false} style={styles.shareCard} testID="savings-share-card">
            <Text style={styles.shareBrand}>AsliTotal</Text>
            {savingsShareLines(latest).map((line) => (
              <Text key={line} style={styles.shareLine}>
                {line}
              </Text>
            ))}
          </View>
          <Button
            testID="share-savings"
            label={t('savings.share')}
            onPress={() => card.current && onShare(card.current)}
          />
        </>
      )}

      <Pressable accessibilityRole="link" onPress={onHowWeCalculate} testID="how-we-calculate">
        <Text style={styles.link}>{t('savings.how')}</Text>
      </Pressable>

      <Text style={styles.section}>{t('savings.household')}</Text>
      {household ? (
        <>
          <Text style={styles.body} testID="household-name">
            {t('savings.householdMembers', { name: household.name, count: household.members })}
          </Text>
          <Button
            testID="invite-household"
            variant="secondary"
            label={t('savings.invite')}
            onPress={() => onInvite(household.id)}
          />
        </>
      ) : (
        <Button
          testID="create-household"
          variant="secondary"
          label={t('savings.createHousehold')}
          onPress={onCreateHousehold}
        />
      )}

      <Text style={styles.section}>{t('savings.alerts')}</Text>
      {alerts.length === 0 ? <Text style={styles.muted}>{t('savings.noAlerts')}</Text> : null}
      {alerts.map((a) => (
        <View key={a.id} style={styles.row} testID={`alert-${a.id}`}>
          <Text style={[styles.body, styles.flex]}>
            {alertTitles[a.product_id] ?? a.product_title} ·{' '}
            {a.target_price_paise != null
              ? t('savings.below', { price: rupees(a.target_price_paise) })
              : t('savings.belowUnit', { price: rupees(a.target_unit_price_paise ?? 0) })}
          </Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={t('savings.deleteAlert')}
            onPress={() => onDeleteAlert(a.id)}
            testID={`delete-alert-${a.id}`}
          >
            <Text style={styles.link}>{t('savings.deleteAlert')}</Text>
          </Pressable>
        </View>
      ))}
      <NotAffiliated />
    </ScrollView>
  );
}

function Stat({ label, value, good }: { label: string; value: string; good?: boolean }) {
  return (
    <View style={styles.stat}>
      <Text style={styles.muted}>{label}</Text>
      <Text style={[styles.statValue, good && { color: colors.ok }]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { padding: 20, gap: 12 },
  title: { fontSize: 22, fontWeight: '700', color: colors.text },
  section: { fontSize: 17, fontWeight: '600', color: colors.text, marginTop: 8 },
  card: { borderWidth: 1, borderColor: colors.border, borderRadius: 12, padding: 14, gap: 8 },
  cardTitle: { fontSize: 16, fontWeight: '600', color: colors.text },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 },
  flex: { flex: 1 },
  stat: { gap: 2 },
  statValue: { fontSize: 18, fontWeight: '700', color: colors.text },
  body: { fontSize: 15, color: colors.text },
  muted: { fontSize: 13, color: colors.muted },
  link: { color: colors.accent, fontSize: 15, fontWeight: '600' },
  chart: { flexDirection: 'row', alignItems: 'flex-end', gap: 10, height: 130, paddingTop: 10 },
  barCol: { alignItems: 'center', gap: 4, flex: 1 },
  bar: { width: '70%', backgroundColor: colors.accent, borderRadius: 4 },
  barLabel: { fontSize: 11, color: colors.muted },
  shareCard: { backgroundColor: '#0B3D91', padding: 18, borderRadius: 14, gap: 4 },
  shareBrand: { color: '#CFE0FF', fontSize: 13, fontWeight: '600' },
  shareLine: { color: '#fff', fontSize: 16 },
});
