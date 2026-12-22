import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Linking, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { colors } from '@/components/theme';
import { SponsoredCard } from '@/components/SponsoredCard';
import { track } from '@/lib/analytics';
import { clickOut } from '@/lib/api';
import { rupees } from '@/lib/money';
import { useActivity } from '@/state/activity';

import { ChecklistSheet } from './ChecklistSheet';
import { OptionCard } from './OptionCard';
import { optionName, orderOptions, splitSaving } from './logic';
import type { Quote, QuoteOption } from './types';

type Props = {
  quote: Quote;
  now?: Date;
  click?: (optionId: string, platform: string) => Promise<{ url: string }>;
  openUrl?: (url: string) => Promise<unknown>;
  onVerify?: (quoteId: string) => void;
};

export function ResultsScreen({
  quote,
  now = new Date(),
  click = (id, p) => clickOut(id, p as never),
  openUrl = (url) => Linking.openURL(url),
  onVerify = (quoteId) => router.push({ pathname: '/xray/intake', params: { quoteId } }),
}: Props) {
  const { t } = useTranslation();
  const [sheet, setSheet] = useState<{ option: QuoteOption; platform: string } | null>(null);
  const recordClickOut = useActivity((s) => s.recordClickOut);
  const { singles, splits, excluded } = orderOptions(quote);

  useEffect(() => {
    track('compare_viewed', {
      options: quote.options.length,
      has_split: splits.length > 0,
    });
    if (splits.length > 0) track('split_shown', { platforms: splits[0].platforms.join('+') });
  }, [quote.quote_id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function open(option: QuoteOption, platform: string) {
    const { url } = await click(option.option_id, platform);
    track('deeplink_clicked', { platform, kind: option.kind, rank: option.rank ?? 0 });
    recordClickOut(platform, quote.quote_id);
    setSheet(null);
    await openUrl(url);
  }

  return (
    <View style={styles.flex}>
      <ScrollView contentContainerStyle={styles.container} testID="results">
        {quote.explanation.map((line) => (
          <Text key={line} style={styles.summary}>
            {line}
          </Text>
        ))}
        {singles.map((o) => (
          <OptionCard
            key={o.option_id}
            option={o}
            now={now}
            onOpen={(opt, p) => setSheet({ option: opt, platform: p })}
          />
        ))}
        {splits.map((o) => {
          const saving = splitSaving(quote, o);
          return (
            <OptionCard
              key={o.option_id}
              option={o}
              now={now}
              highlight={`${t('results.split')}${
                saving != null && saving > 0
                  ? ` · ${t('results.splitSaves', { amount: rupees(saving) })}`
                  : ''
              }`}
              onOpen={(opt, p) => setSheet({ option: opt, platform: p })}
            />
          );
        })}
        {(quote.sponsored ?? []).map((card) => (
          <SponsoredCard key={card.placement_id} card={card} />
        ))}
        {excluded.length ? (
          <View style={styles.excluded}>
            <Text style={styles.section}>{t('results.excludedTitle')}</Text>
            {excluded.map((o) => (
              <Text key={o.option_id} style={styles.muted} testID={`excluded-${o.platforms[0]}`}>
                {optionName(o)}:{' '}
                {t(`results.excluded_${o.excluded_reason}`, {
                  defaultValue: o.excluded_reason ?? '',
                })}
              </Text>
            ))}
          </View>
        ) : null}
        <Button
          testID="verify-checkout"
          variant="secondary"
          label={t('results.verify')}
          onPress={() => onVerify(quote.quote_id)}
        />
        <Text style={styles.disclaimer} testID="disclaimer">
          {quote.disclaimer}
        </Text>
        <Text style={styles.disclaimer} testID="affiliate-disclosure">
          {quote.affiliate_disclosure ?? t('results.affiliateDisclosure')}
        </Text>
      </ScrollView>
      <ChecklistSheet
        option={sheet?.option ?? null}
        platform={sheet?.platform ?? null}
        onOpen={open}
        onClose={() => setSheet(null)}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  container: { padding: 16, gap: 12 },
  summary: { fontSize: 15, color: colors.text },
  section: { fontSize: 15, fontWeight: '600', color: colors.text },
  excluded: { gap: 4, marginTop: 8 },
  muted: { fontSize: 14, color: colors.muted },
  disclaimer: { fontSize: 12, color: colors.muted, marginTop: 12, textAlign: 'center' },
});
