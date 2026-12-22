import { useState } from 'react';
import { FlatList, Pressable, StyleSheet, Switch, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { QtyStepper } from '@/components/QtyStepper';
import { colors } from '@/components/theme';
import { ApiError, compareCart, saveRegularCart, type CompareBody, type QuoteOut } from '@/lib/api';
import { istClock, lateNightLikely } from '@/lib/format';
import { MAX_QTY, useCart, type Rain } from '@/state/cart';

type Props = {
  pincode: string | null;
  onResult: (quote: QuoteOut) => void;
  now?: () => Date;
  compare?: (body: CompareBody) => Promise<QuoteOut>;
  saveRegular?: typeof saveRegularCart;
};

const RAIN_OPTIONS: { value: Rain; key: 'rainYes' | 'rainNo' | 'rainUnknown' }[] = [
  { value: 'yes', key: 'rainYes' },
  { value: 'no', key: 'rainNo' },
  { value: 'unknown', key: 'rainUnknown' },
];

export function CartScreen({
  pincode,
  onResult,
  now = () => new Date(),
  compare = compareCart,
  saveRegular = saveRegularCart,
}: Props) {
  const { t } = useTranslation();
  const { items, rain, isRegular, savedCartId, setQty, add, setRain, setRegular } = useCart();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const time = now();

  async function toggleRegular(on: boolean) {
    setNote(null);
    if (!pincode) {
      setError(t('cart.noPincode'));
      return;
    }
    try {
      const id = await saveRegular(
        savedCartId,
        pincode,
        items.map((i) => ({ product_id: i.productId, qty: i.qty })),
        on,
      );
      setRegular(on, id);
      if (on) setNote(t('cart.regularSaved'));
    } catch {
      setError(t('cart.regularFailed'));
    }
  }

  async function runCompare() {
    if (!pincode) {
      setError(t('cart.noPincode'));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const quote = await compare({
        items: items.map((i) => ({ product_id: i.productId, qty: i.qty })),
        pincode,
        conditions: { rain: rain === 'unknown' ? null : rain === 'yes' },
        include_split: true,
      });
      onResult(quote);
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 429 ? t('cart.rateLimited') : t('cart.compareFailed'),
      );
    } finally {
      setBusy(false);
    }
  }

  if (items.length === 0) {
    return (
      <View style={styles.container}>
        <Text style={styles.muted} testID="cart-empty">
          {t('cart.empty')}
        </Text>
      </View>
    );
  }

  return (
    <View style={styles.container}>
      <FlatList
        data={items}
        keyExtractor={(i) => i.productId}
        ItemSeparatorComponent={() => <View style={styles.sep} />}
        renderItem={({ item }) => (
          <View style={styles.row}>
            <Text style={styles.title}>{item.title}</Text>
            <QtyStepper
              testID={`cart-${item.productId}`}
              name={item.title}
              qty={item.qty}
              max={MAX_QTY}
              onAdd={() => add(item.productId, item.title)}
              onChange={(n) => setQty(item.productId, n)}
            />
          </View>
        )}
        ListFooterComponent={
          <View style={styles.footer}>
            <View style={styles.switchRow}>
              <Text style={styles.label}>{t('cart.regular')}</Text>
              <Switch
                testID="regular-switch"
                accessibilityLabel={t('cart.regular')}
                value={isRegular}
                onValueChange={toggleRegular}
              />
            </View>
            {note ? <Text style={styles.muted}>{note}</Text> : null}
            <Text style={styles.time} testID="time-context">
              {t('cart.now', { time: istClock(time) })}
              {lateNightLikely(time) ? `, ${t('cart.lateNight')}` : ''}
            </Text>
            <Text style={styles.label} nativeID="rain-label">
              {t('cart.rain')}
            </Text>
            <View style={styles.segment} accessibilityRole="radiogroup">
              {RAIN_OPTIONS.map((o) => {
                const selected = rain === o.value;
                return (
                  <Pressable
                    key={o.value}
                    testID={`rain-${o.value}`}
                    accessibilityRole="radio"
                    accessibilityState={{ checked: selected }}
                    accessibilityLabel={`${t('cart.rain')} ${t(`cart.${o.key}`)}`}
                    onPress={() => setRain(o.value)}
                    style={[styles.segItem, selected && styles.segSelected]}
                  >
                    <Text style={[styles.segText, selected && styles.segTextSelected]}>
                      {t(`cart.${o.key}`)}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
            {error ? (
              <Text style={styles.error} accessibilityRole="alert" testID="cart-error">
                {error}
              </Text>
            ) : null}
          </View>
        }
      />
      <View style={styles.cta}>
        <Button testID="compare" label={t('cart.compare')} onPress={runCompare} busy={busy} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, padding: 16 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 8 },
  title: { flex: 1, fontSize: 16, color: colors.text },
  sep: { height: 1, backgroundColor: colors.border },
  footer: { gap: 10, paddingTop: 16 },
  switchRow: {
    minHeight: 48,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  label: { fontSize: 16, color: colors.text },
  time: { fontSize: 15, color: colors.muted },
  segment: { flexDirection: 'row', gap: 8 },
  segItem: {
    flex: 1,
    minHeight: 48,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
  },
  segSelected: { borderColor: colors.accent, backgroundColor: colors.accent },
  segText: { fontSize: 15, color: colors.text },
  segTextSelected: { color: '#fff', fontWeight: '600' },
  muted: { fontSize: 15, color: colors.muted },
  error: { color: colors.danger, fontSize: 14 },
  cta: { paddingTop: 12 },
});
