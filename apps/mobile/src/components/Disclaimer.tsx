import { StyleSheet, Text } from 'react-native';
import { useTranslation } from 'react-i18next';

import { colors } from './theme';

export function NotAffiliated() {
  const { t } = useTranslation();
  return (
    <Text style={styles.note} testID="not-affiliated">
      {t('common.notAffiliated')}
    </Text>
  );
}

const styles = StyleSheet.create({
  note: { fontSize: 13, color: colors.muted, textAlign: 'center' },
});
