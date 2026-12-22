import { router } from 'expo-router';
import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { colors } from '@/components/theme';

export default function XrayTab() {
  const { t } = useTranslation();
  return (
    <View style={styles.container}>
      <Text style={styles.body}>{t('xray.body')}</Text>
      <Button
        testID="open-contribute"
        label={t('xray.open')}
        onPress={() => router.push('/contribute')}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, padding: 24, gap: 16 },
  body: { fontSize: 16, color: colors.text },
});
