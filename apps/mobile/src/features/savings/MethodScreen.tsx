import { ScrollView, StyleSheet, Text } from 'react-native';
import { useTranslation } from 'react-i18next';

import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';

/** Short version of docs/savings-method.md. */
export function MethodScreen() {
  const { t } = useTranslation();
  const points = ['fees', 'avoidable', 'savings', 'usual', 'matched', 'household', 'privacy'];
  return (
    <ScrollView contentContainerStyle={styles.container}>
      {points.map((p) => (
        <Text key={p} style={styles.body} testID={`method-${p}`}>
          {t(`savings.method.${p}`)}
        </Text>
      ))}
      <NotAffiliated />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: 20, gap: 14 },
  body: { fontSize: 15, color: colors.text, lineHeight: 22 },
});
