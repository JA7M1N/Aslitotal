import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { router } from 'expo-router';
import { FlatList, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { OfflineBanner } from '@/components/OfflineBanner';
import { QtyStepper } from '@/components/QtyStepper';
import { colors } from '@/components/theme';
import { track } from '@/lib/analytics';
import { searchProducts, type ProductSummary } from '@/lib/api';
import { rupees } from '@/lib/money';
import { useDebouncedValue } from '@/lib/useDebounce';
import { cartCount, MAX_QTY, useCart } from '@/state/cart';

import { packText, productTitle } from './format';

type Props = {
  pincode: string | null;
  search?: (q: string, pincode: string | null) => Promise<ProductSummary[]>;
  onViewCart?: () => void;
};

export function SearchScreen({
  pincode,
  search = searchProducts,
  onViewCart = () => router.push('/cart'),
}: Props) {
  const { t } = useTranslation();
  const [text, setText] = useState('');
  const q = useDebouncedValue(text.trim());
  const items = useCart((s) => s.items);
  const add = useCart((s) => s.add);
  const setQty = useCart((s) => s.setQty);

  const query = useQuery({
    queryKey: ['search', q, pincode],
    queryFn: async () => {
      const r = await search(q, pincode);
      track('search_performed', { query_length: q.length, result_count: r.length, pincode });
      return r;
    },
    enabled: q.length >= 2,
    staleTime: 60_000,
  });

  const qtyOf = (id: string) => items.find((i) => i.productId === id)?.qty ?? 0;
  const count = cartCount(items);

  function renderItem({ item }: { item: ProductSummary }) {
    const title = productTitle(item);
    const pr = item.prices;
    return (
      <View style={styles.row} testID={`result-${item.id}`}>
        <View style={styles.info}>
          <Text style={styles.brand}>{item.brand}</Text>
          <Text style={styles.name}>{item.name}</Text>
          <Text style={styles.meta}>{packText(item)}</Text>
          {pr ? (
            <Text style={styles.price}>
              {t('search.priceRange', {
                min: rupees(pr.price_min_paise),
                max: rupees(pr.price_max_paise),
              })}{' '}
              <Text style={styles.meta}>
                {t('search.unitRange', {
                  min: rupees(pr.unit_price_min_paise),
                  max: rupees(pr.unit_price_max_paise),
                  basis: item.unit_basis,
                })}{' '}
                {t('search.onApps', { count: pr.platform_count })}
              </Text>
            </Text>
          ) : null}
        </View>
        <QtyStepper
          testID={`qty-${item.id}`}
          name={title}
          qty={qtyOf(item.id)}
          max={MAX_QTY}
          onAdd={() => add(item.id, title)}
          onChange={(n) => setQty(item.id, n)}
        />
      </View>
    );
  }

  let body: React.ReactNode;
  if (q.length < 2) {
    body = <Text style={styles.empty}>{t('search.emptyPrompt')}</Text>;
  } else if (query.isError) {
    body = (
      <View style={styles.center}>
        <Text style={styles.error} accessibilityRole="alert" testID="search-error">
          {t('search.error')}
        </Text>
        <Button variant="secondary" label={t('common.retry')} onPress={() => query.refetch()} />
      </View>
    );
  } else if (query.isPending) {
    body = <Text style={styles.empty}>{t('common.loading')}</Text>;
  } else if (query.data.length === 0) {
    body = (
      <Text style={styles.empty} testID="search-empty">
        {t('search.noResults', { query: q })}
      </Text>
    );
  } else {
    body = (
      <FlatList
        data={query.data}
        keyExtractor={(p) => p.id}
        renderItem={renderItem}
        keyboardShouldPersistTaps="handled"
        ItemSeparatorComponent={() => <View style={styles.sep} />}
      />
    );
  }

  return (
    <View style={styles.container}>
      <OfflineBanner />
      <TextInput
        testID="search-input"
        accessibilityLabel={t('search.label')}
        style={styles.input}
        value={text}
        onChangeText={setText}
        placeholder={t('search.placeholder')}
        autoCorrect={false}
        returnKeyType="search"
      />
      <View style={styles.body}>{body}</View>
      {count > 0 ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${t('search.cartCount', { count })}. ${t('search.viewCart')}`}
          onPress={onViewCart}
          testID="view-cart"
        >
          <Text style={styles.cart} testID="cart-count" accessibilityLiveRegion="polite">
            {t('search.cartCount', { count })} · {t('search.viewCart')}
          </Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  input: {
    margin: 16,
    minHeight: 48,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    paddingHorizontal: 12,
    fontSize: 16,
  },
  body: { flex: 1, paddingHorizontal: 16 },
  center: { gap: 12, alignItems: 'flex-start' },
  row: { flexDirection: 'row', alignItems: 'center', paddingVertical: 10, gap: 8 },
  info: { flex: 1, gap: 2 },
  brand: { fontSize: 13, color: colors.muted },
  name: { fontSize: 16, color: colors.text, fontWeight: '500' },
  meta: { fontSize: 13, color: colors.muted },
  price: { fontSize: 14, color: colors.text, fontWeight: '600' },
  sep: { height: 1, backgroundColor: colors.border },
  empty: { fontSize: 15, color: colors.muted, marginTop: 8 },
  error: { fontSize: 15, color: colors.danger },
  cart: {
    padding: 14,
    textAlign: 'center',
    fontSize: 16,
    fontWeight: '600',
    color: '#fff',
    backgroundColor: colors.accent,
  },
});
