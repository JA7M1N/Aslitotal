import { router } from 'expo-router';
import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';

export default function XrayTab() {
  const { t } = useTranslation();
  return (
    <View style={styles.container}>
      <Text style={styles.title} accessibilityRole="header">
        {t('xray.title')}
      </Text>
      <Text style={styles.body}>{t('xray.body')}</Text>
      <Text style={styles.muted}>{t('xray.privacy')}</Text>
      <Button
        testID="open-intake"
        label={t('xray.pick')}
        onPress={() => router.push('/xray/intake')}
      />
      <NotAffiliated />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, padding: 24, gap: 16 },
  title: { fontSize: 22, fontWeight: '700', color: colors.text },
  body: { fontSize: 16, color: colors.text },
  muted: { fontSize: 14, color: colors.muted },
});
