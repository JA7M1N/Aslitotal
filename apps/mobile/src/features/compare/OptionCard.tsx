import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { colors } from '@/components/theme';
import { track } from '@/lib/analytics';
import { confidenceLevel, formatRange, minutesAgo } from '@/lib/format';
import { rupees } from '@/lib/money';

import { linesFor, optionName, platformName, substituteNote } from './logic';
import type { QuoteOption } from './types';

type Props = {
  option: QuoteOption;
  now: Date;
  highlight?: string | null; // label shown above a highlighted card (split)
  onOpen?: (option: QuoteOption, platform: string) => void;
};

const PILL = {
  high: { bg: '#DCFAE6', fg: colors.ok },
  medium: { bg: '#FEF0C7', fg: '#93370D' },
  low: { bg: '#FEE4E2', fg: colors.danger },
};

export function OptionCard({ option: o, now, highlight, onOpen }: Props) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const name = optionName(o);
  const level = confidenceLevel(o.confidence);
  const mins = minutesAgo(o.last_observed_at, now);
  const seen =
    mins == null
      ? null
      : mins < 1
        ? t('results.seenNow')
        : mins < 120
          ? t('results.seenMinutes', { count: mins })
          : t('results.seenHours', { count: Math.floor(mins / 60) });
  const badge = o.accuracy_badge;
  const testID = `option-${o.platforms.join('-')}`;

  function toggle() {
    if (!open) track('option_expanded', { kind: o.kind, platforms: o.platforms.join('+') });
    setOpen(!open);
  }

  return (
    <View style={[styles.card, highlight ? styles.highlight : null]} testID={testID}>
      {highlight ? <Text style={styles.highlightText}>{highlight}</Text> : null}
      <View style={styles.head}>
        <Text style={styles.name} accessibilityRole="header">
          {o.rank ? `${t('results.rank', { rank: o.rank })} ` : ''}
          {name}
        </Text>
        <View
          style={[styles.pill, { backgroundColor: PILL[level].bg }]}
          testID={`${testID}-confidence`}
        >
          <Text style={[styles.pillText, { color: PILL[level].fg }]}>
            {t(`results.confidence_${level}`)}
          </Text>
        </View>
      </View>
      <Text style={styles.total} testID={`${testID}-total`}>
        {rupees(o.total_expected)}
      </Text>
      {o.total_min !== o.total_max ? (
        <Text style={styles.range} testID={`${testID}-range`}>
          {t('results.range', { range: formatRange(o.total_min, o.total_max) })}
        </Text>
      ) : null}
      <Text style={styles.meta} testID={`${testID}-badge`}>
        {badge.n > 0 && badge.pct_within_10 != null
          ? t('results.verified', { pct: Math.round(badge.pct_within_10), n: badge.n })
          : t('results.notVerified')}
      </Text>
      {seen ? <Text style={styles.meta}>{seen}</Text> : null}
      {o.nudges.length ? (
        <View style={styles.chips}>
          {o.nudges.map((n) => (
            <View key={n} style={styles.chip}>
              <Text style={styles.chipText}>{n}</Text>
            </View>
          ))}
        </View>
      ) : null}
      <Pressable
        testID={`${testID}-toggle`}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={t(open ? 'results.collapse' : 'results.expand', { name })}
        onPress={toggle}
        style={styles.toggle}
      >
        <Text style={styles.toggleText}>
          {open ? '▲' : '▼'} {t('results.subtotal')} & fees
        </Text>
      </Pressable>
      {open ? (
        <View style={styles.breakdown} testID={`${testID}-breakdown`}>
          <Row label={t('results.subtotal')} value={rupees(o.subtotal_paise)} />
          {o.fee_lines.map((f) => (
            <Row
              key={`${f.platform_id}-${f.fee_id}`}
              testID={`fee-${f.platform_id}-${f.fee_id}`}
              label={`${o.kind === 'split' ? `${platformName(f.platform_id)}: ` : ''}${f.label}${
                f.assumed ? ` (${t('results.estimated')})` : ''
              }`}
              value={formatRange(f.min, f.max)}
              hint={f.reason}
            />
          ))}
          {o.missing_penalty_paise > 0 ? (
            <Row label={t('results.missingAllowance')} value={rupees(o.missing_penalty_paise)} />
          ) : null}
          <Row label={t('results.total')} value={rupees(o.total_expected)} bold />
          <Text style={styles.section}>{t('results.items')}</Text>
          {o.platforms.map((p) =>
            linesFor(o, p).map((l) => (
              <View key={`${p}-${l.product_id}`} style={styles.item}>
                <Text style={styles.itemText}>
                  {o.kind === 'split' ? `${platformName(p)}: ` : ''}
                  {l.qty} x {l.substitute_title ?? l.title} · {rupees(l.line_total_paise)}
                </Text>
                {l.substitute_title ? (
                  <Text style={styles.warn} testID={`substitute-${l.product_id}`}>
                    {substituteNote(l)} (for {l.title})
                  </Text>
                ) : null}
              </View>
            )),
          )}
          {o.missing.map((m) => (
            <Text key={m.product_id} style={styles.warn} testID={`missing-${m.product_id}`}>
              {t('results.notAvailable')}: {m.title}
            </Text>
          ))}
          {o.explanation.map((e) => (
            <Text key={e} style={styles.meta}>
              {e}
            </Text>
          ))}
        </View>
      ) : null}
      {onOpen && o.rank != null ? (
        <View style={styles.actions}>
          {o.platforms.map((p) => (
            <Button
              key={p}
              testID={`open-${o.platforms.join('-')}-${p}`}
              label={t('results.open', { name: platformName(p) })}
              onPress={() => onOpen(o, p)}
              style={styles.flex}
            />
          ))}
        </View>
      ) : null}
    </View>
  );
}

function Row({
  label,
  value,
  hint,
  bold,
  testID,
}: {
  label: string;
  value: string;
  hint?: string;
  bold?: boolean;
  testID?: string;
}) {
  return (
    <View style={styles.row} testID={testID}>
      <View style={styles.flex}>
        <Text style={[styles.rowLabel, bold && styles.bold]}>{label}</Text>
        {hint ? <Text style={styles.hint}>{hint}</Text> : null}
      </View>
      <Text style={[styles.rowValue, bold && styles.bold]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 12,
    padding: 14,
    gap: 6,
    backgroundColor: '#fff',
  },
  highlight: { borderColor: colors.accent, borderWidth: 2 },
  highlightText: { color: colors.accent, fontWeight: '700', fontSize: 14 },
  head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  name: { fontSize: 18, fontWeight: '600', color: colors.text, flex: 1 },
  pill: { borderRadius: 12, paddingHorizontal: 10, paddingVertical: 4 },
  pillText: { fontSize: 12, fontWeight: '600' },
  total: { fontSize: 32, fontWeight: '700', color: colors.text },
  range: { fontSize: 15, color: colors.muted },
  meta: { fontSize: 13, color: colors.muted },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  chip: {
    backgroundColor: colors.chipBg,
    borderRadius: 14,
    paddingHorizontal: 10,
    paddingVertical: 6,
  },
  chipText: { fontSize: 13, color: colors.text },
  toggle: { minHeight: 48, justifyContent: 'center' },
  toggleText: { color: colors.accent, fontSize: 15, fontWeight: '600' },
  breakdown: { gap: 6 },
  row: { flexDirection: 'row', gap: 8, alignItems: 'flex-start' },
  rowLabel: { fontSize: 14, color: colors.text },
  rowValue: { fontSize: 14, color: colors.text },
  hint: { fontSize: 12, color: colors.muted },
  bold: { fontWeight: '700' },
  section: { fontSize: 14, fontWeight: '600', marginTop: 8 },
  item: { gap: 2 },
  itemText: { fontSize: 14, color: colors.text },
  warn: { fontSize: 13, color: '#93370D' },
  actions: { flexDirection: 'row', gap: 8, marginTop: 6 },
  flex: { flex: 1 },
});
