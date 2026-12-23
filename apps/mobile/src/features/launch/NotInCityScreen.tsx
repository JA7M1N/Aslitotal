import { useMutation } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { joinWaitlist } from '@/lib/launch';

type Props = { pincode: string; city: string | null };

/** Shown on the Compare tab outside launch cities. Fee X-ray still works everywhere. */
export function NotInCityScreen({ pincode, city }: Props) {
  const { t } = useTranslation();
  const join = useMutation({ mutationFn: () => joinWaitlist(pincode) });
  return (
    <View style={styles.wrap} accessibilityRole="summary">
      <Text style={styles.title}>{t('launch.title')}</Text>
      <Text style={styles.body}>{t('launch.body', { city: city ?? pincode })}</Text>
      {join.isSuccess ? (
        <Text style={styles.done} accessibilityLiveRegion="polite">
          {t('launch.joined')}
        </Text>
      ) : (
        <Pressable
          accessibilityRole="button"
          style={styles.primary}
          disabled={join.isPending}
          onPress={() => join.mutate()}
        >
          <Text style={styles.primaryText}>
            {join.isPending ? t('launch.joining') : t('launch.join')}
          </Text>
        </Pressable>
      )}
      {join.isError ? <Text style={styles.error}>{t('launch.error')}</Text> : null}
      <Text style={styles.body}>{t('launch.xrayHint')}</Text>
      <Pressable
        accessibilityRole="button"
        style={styles.secondary}
        onPress={() => router.push('/xray')}
      >
        <Text style={styles.secondaryText}>{t('launch.openXray')}</Text>
      </Pressable>
      <Pressable accessibilityRole="button" onPress={() => router.push('/location')}>
        <Text style={styles.link}>{t('launch.changePincode')}</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { flex: 1, padding: 24, gap: 14, justifyContent: 'center' },
  title: { fontSize: 22, fontWeight: '700' },
  body: { fontSize: 15, color: '#333' },
  done: { fontSize: 15, color: '#0a7a3d', fontWeight: '600' },
  error: { color: '#b00020' },
  primary: { backgroundColor: '#208AEF', padding: 14, borderRadius: 10, alignItems: 'center' },
  primaryText: { color: '#fff', fontWeight: '700', fontSize: 16 },
  secondary: {
    borderColor: '#208AEF',
    borderWidth: 1,
    padding: 12,
    borderRadius: 10,
    alignItems: 'center',
  },
  secondaryText: { color: '#208AEF', fontWeight: '600' },
  link: { color: '#208AEF', textAlign: 'center' },
});
