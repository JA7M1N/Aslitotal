import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';

/** Shown after a checkout verification is sent. */
export function ThanksScreen({
  peopleHelped,
  onSeeXray,
}: {
  peopleHelped: number | null;
  onSeeXray: () => void;
}) {
  const { t } = useTranslation();
  return (
    <View style={styles.container}>
      <Text style={styles.title} accessibilityRole="header">
        {t('verify.thanksTitle')}
      </Text>
      <Text style={styles.body} testID="people-helped">
        {peopleHelped && peopleHelped > 1
          ? t('verify.helped', {
              count: peopleHelped,
              people: peopleHelped.toLocaleString('en-IN'),
            })
          : t('verify.helpedSoon')}
      </Text>
      <Button testID="see-xray" label={t('verify.seeXray')} onPress={onSeeXray} />
      <NotAffiliated />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, padding: 24, gap: 16, justifyContent: 'center' },
  title: { fontSize: 24, fontWeight: '700', color: colors.text },
  body: { fontSize: 17, color: colors.text },
});
