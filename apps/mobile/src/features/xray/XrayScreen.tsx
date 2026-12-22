import * as Sharing from 'expo-sharing';
import { useRef, useState } from 'react';
import { ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { captureRef } from 'react-native-view-shot';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';
import { platformName } from '@/features/compare/logic';
import { track } from '@/lib/analytics';
import { formatRange } from '@/lib/format';
import { rupees } from '@/lib/money';

import type { Xray } from './api';
import { cheaperAlternatives, headline, shareCardLines } from './logic';
import { ShareCard, type ShareCardRef } from './ShareCard';

export type ShareImage = (view: ShareCardRef) => Promise<void>;

export const shareImage: ShareImage = async (view) => {
  const uri = await captureRef(view, { format: 'png', quality: 1, result: 'tmpfile' });
  if (await Sharing.isAvailableAsync()) await Sharing.shareAsync(uri, { mimeType: 'image/png' });
};

export function XrayScreen({ xray, share = shareImage }: { xray: Xray; share?: ShareImage }) {
  const { t } = useTranslation();
  const [withItems, setWithItems] = useState(false);
  const card = useRef<ShareCardRef>(null);
  const savings = new Map(cheaperAlternatives(xray).map((r) => [r.alt.platform_id, r.saving]));
  const listed = xray.alternatives.filter((a) => !a.excluded_reason).slice(0, 4);
  const cardLines = shareCardLines(xray, withItems);

  if (xray.status === 'rejected' || (xray.status !== 'pending' && !xray.parsed)) {
    return (
      <View style={styles.center}>
        <Text style={styles.body} testID="xray-unreadable">
          {t('xray.result.unreadable')}
        </Text>
      </View>
    );
  }

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text style={styles.title} accessibilityRole="header" testID="xray-headline">
        {headline(xray, t)}
      </Text>
      {xray.platform_id ? <Text style={styles.muted}>{platformName(xray.platform_id)}</Text> : null}
      {!xray.consistency_ok ? (
        <Text style={styles.warn} testID="xray-inconsistent">
          {t('xray.result.inconsistent')}
        </Text>
      ) : null}

      {xray.fee_explanations.map((f) => (
        <View key={`${f.fee_type}-${f.label}`} style={styles.card} testID={`fee-${f.fee_type}`}>
          <View style={styles.row}>
            <Text style={styles.feeLabel}>{f.label}</Text>
            <Text style={styles.feeAmount}>{rupees(f.amount_paise)}</Text>
          </View>
          <Text style={styles.body}>{f.what_it_is}</Text>
          {f.avoidable ? (
            <Text style={styles.tip}>{f.how_to_avoid}</Text>
          ) : f.how_to_avoid ? (
            <Text style={styles.muted}>{f.how_to_avoid}</Text>
          ) : null}
        </View>
      ))}
      {xray.fee_explanations.length === 0 ? (
        <Text style={styles.body}>{t('xray.result.noFees')}</Text>
      ) : null}

      {xray.avoidable_total_paise > 0 ? (
        <Text style={styles.avoidable} testID="xray-avoidable">
          {t('xray.result.avoidable', { amount: rupees(xray.avoidable_total_paise) })}
        </Text>
      ) : null}

      <Text style={styles.section}>{t('xray.result.elsewhere')}</Text>
      {listed.map((alt) => {
        const saving = savings.get(alt.platform_id);
        return (
          <View key={alt.platform_id} style={styles.row} testID={`alt-${alt.platform_id}`}>
            <Text style={styles.body}>{platformName(alt.platform_id)}</Text>
            <Text style={saving ? styles.tip : styles.body}>
              {formatRange(alt.total_min, alt.total_max)}
              {saving ? ` · ${t('xray.result.save', { amount: rupees(saving) })}` : ''}
            </Text>
          </View>
        );
      })}
      {savings.size === 0 ? (
        <Text style={styles.muted} testID="xray-no-cheaper">
          {xray.unmatched_items > 0
            ? t('xray.result.partialMatch', {
                matched: xray.matched_items,
                total: xray.matched_items + xray.unmatched_items,
              })
            : t('xray.result.noCheaper')}
        </Text>
      ) : null}

      <Text style={styles.section}>{t('xray.result.shareTitle')}</Text>
      <ShareCard ref={card} {...cardLines} />
      <View style={styles.row}>
        <Text style={styles.body}>{t('xray.result.includeItems')}</Text>
        <Switch
          testID="include-items"
          value={withItems}
          onValueChange={setWithItems}
          accessibilityLabel={t('xray.result.includeItems')}
        />
      </View>
      <Button
        testID="share-xray"
        label={t('xray.result.share')}
        onPress={async () => {
          if (!card.current) return;
          track('xray_shared', { with_items: withItems });
          track('share_card_created', { card: 'xray' });
          await share(card.current);
        }}
      />
      <NotAffiliated />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: 20, gap: 12 },
  center: { flex: 1, padding: 24, justifyContent: 'center' },
  title: { fontSize: 22, fontWeight: '700', color: colors.text },
  section: { fontSize: 17, fontWeight: '600', color: colors.text, marginTop: 12 },
  card: { borderWidth: 1, borderColor: colors.border, borderRadius: 12, padding: 14, gap: 4 },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 },
  feeLabel: { fontSize: 16, fontWeight: '600', color: colors.text },
  feeAmount: { fontSize: 16, fontWeight: '700', color: colors.text },
  body: { fontSize: 15, color: colors.text },
  muted: { fontSize: 14, color: colors.muted },
  tip: { fontSize: 14, color: colors.ok, fontWeight: '600' },
  warn: { fontSize: 14, color: colors.danger },
  avoidable: { fontSize: 17, fontWeight: '700', color: colors.ok },
});
