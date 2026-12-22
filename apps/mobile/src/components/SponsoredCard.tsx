import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { colors } from '@/components/theme';
import type { Schemas } from '@/lib/api';
import { packText } from '@/features/search/format';

export type Sponsored = Schemas['SponsoredCard'];

/**
 * A paid placement. Always shows the "Sponsored" label and the brand, sits outside the ranked
 * list, and never carries a price claim or a rank.
 */
export function SponsoredCard({ card, onAdd }: { card: Sponsored; onAdd?: () => void }) {
  const { t } = useTranslation();
  const p = card.product;
  // The server enforces it too, but the label must say "Sponsored" whatever the placement text.
  const label = /sponsored/i.test(card.label) ? card.label : `Sponsored · ${card.label}`;
  const qty = packText({ net_qty: p.net_qty, unit: p.unit as 'g', pack_count: p.pack_count });
  return (
    <View
      style={styles.card}
      testID={`sponsored-${card.placement_id}`}
      accessibilityLabel={`${label}: ${card.brand}`}
    >
      <Text style={styles.label} testID="sponsored-label">
        {label} · {card.brand}
      </Text>
      <Text style={styles.title}>
        {p.brand} {p.name}
        {p.variant ? ` ${p.variant}` : ''}
      </Text>
      <Text style={styles.meta}>
        {qty}
        {card.slot === 'substitute_suggestion' ? ` · ${t('sponsored.alternative')}` : ''}
      </Text>
      {onAdd ? (
        <Button
          variant="secondary"
          label={t('sponsored.add')}
          onPress={onAdd}
          testID="sponsored-add"
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderWidth: 1,
    borderColor: colors.border,
    borderStyle: 'dashed',
    borderRadius: 10,
    padding: 12,
    gap: 4,
  },
  label: { fontSize: 12, fontWeight: '700', color: colors.muted, textTransform: 'uppercase' },
  title: { fontSize: 15, color: colors.text },
  meta: { fontSize: 13, color: colors.muted },
});
