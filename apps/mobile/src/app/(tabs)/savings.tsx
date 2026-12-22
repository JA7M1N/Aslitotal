import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { colors } from '@/components/theme';

export default function SavingsTab() {
  const { t } = useTranslation();
  return (
    <View style={styles.container}>
      <Text style={styles.body}>{t('savings.body')}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, padding: 24 },
  body: { fontSize: 16, color: colors.muted },
});
