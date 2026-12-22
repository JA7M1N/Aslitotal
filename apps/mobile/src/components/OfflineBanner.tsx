import { useNetInfo } from '@react-native-community/netinfo';
import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { colors } from './theme';

export function OfflineBanner() {
  const { t } = useTranslation();
  const net = useNetInfo();
  if (net.isConnected !== false) return null;
  return (
    <View style={styles.banner} accessibilityRole="alert" testID="offline-banner">
      <Text style={styles.text}>{t('common.offline')}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: { backgroundColor: colors.bannerBg, padding: 10 },
  text: { color: colors.bannerText, fontSize: 14, textAlign: 'center' },
});
