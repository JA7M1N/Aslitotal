import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { colors } from './theme';

type Props = {
  name: string;
  qty: number;
  onAdd: () => void;
  onChange: (qty: number) => void;
  max: number;
  testID?: string;
};

export function QtyStepper({ name, qty, onAdd, onChange, max, testID }: Props) {
  const { t } = useTranslation();
  if (qty === 0) {
    return (
      <Pressable
        testID={testID ? `${testID}-add` : undefined}
        accessibilityRole="button"
        accessibilityLabel={t('search.addLabel', { name })}
        onPress={onAdd}
        style={[styles.touch, styles.add]}
      >
        <Text style={styles.addText}>{t('search.add')}</Text>
      </Pressable>
    );
  }
  return (
    <View style={styles.row}>
      <Pressable
        testID={testID ? `${testID}-dec` : undefined}
        accessibilityRole="button"
        accessibilityLabel={t('search.decrease', { name })}
        onPress={() => onChange(qty - 1)}
        style={styles.touch}
      >
        <Text style={styles.sign}>−</Text>
      </Pressable>
      <Text
        style={styles.qty}
        testID={testID ? `${testID}-qty` : undefined}
        accessibilityLabel={t('search.qty', { count: qty })}
      >
        {qty}
      </Text>
      <Pressable
        testID={testID ? `${testID}-inc` : undefined}
        accessibilityRole="button"
        accessibilityLabel={t('search.increase', { name })}
        accessibilityState={{ disabled: qty >= max }}
        disabled={qty >= max}
        onPress={() => onChange(qty + 1)}
        style={styles.touch}
      >
        <Text style={styles.sign}>+</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center' },
  touch: { minWidth: 48, minHeight: 48, alignItems: 'center', justifyContent: 'center' },
  add: { borderWidth: 1, borderColor: colors.accent, borderRadius: 10, paddingHorizontal: 14 },
  addText: { color: colors.accent, fontSize: 16, fontWeight: '600' },
  sign: { fontSize: 22, color: colors.accent, fontWeight: '600' },
  qty: { minWidth: 24, textAlign: 'center', fontSize: 16, fontWeight: '600' },
});
