import { useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';
import { startDeviceSession } from '@/lib/api';
import { googleSignInAvailable, signInWithGoogle } from '@/lib/googleAuth';

type Props = {
  onDone: () => void;
  signIn?: () => Promise<boolean>;
  startAnonymous?: () => Promise<unknown>;
  googleAvailable?: boolean;
};

export function WelcomeScreen({
  onDone,
  signIn = signInWithGoogle,
  startAnonymous = startDeviceSession,
  googleAvailable = googleSignInAvailable(),
}: Props) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState<'google' | 'anon' | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function google() {
    setBusy('google');
    setError(null);
    try {
      if (await signIn()) onDone();
    } catch {
      setError(t('welcome.googleFailed'));
    } finally {
      setBusy(null);
    }
  }

  async function anonymous() {
    setBusy('anon');
    setError(null);
    try {
      await startAnonymous();
    } catch {
      // The API may be unreachable; the session is created on the first request instead.
    } finally {
      setBusy(null);
    }
    onDone();
  }

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text style={styles.title} accessibilityRole="header">
        {t('welcome.title')}
      </Text>
      <Text style={styles.tagline}>{t('welcome.tagline')}</Text>
      <View style={styles.points}>
        {(['point1', 'point2', 'point3'] as const).map((k) => (
          <Text key={k} style={styles.point}>
            {'\u2022 '}
            {t(`welcome.${k}`)}
          </Text>
        ))}
      </View>
      {googleAvailable ? (
        <Button
          testID="google-sign-in"
          label={t('welcome.google')}
          onPress={google}
          busy={busy === 'google'}
          disabled={busy !== null}
        />
      ) : (
        <Text style={styles.hint}>{t('welcome.googleUnavailable')}</Text>
      )}
      <Button
        testID="continue-anonymous"
        variant="secondary"
        label={t('welcome.anonymous')}
        onPress={anonymous}
        busy={busy === 'anon'}
        disabled={busy !== null}
      />
      {error ? (
        <Text style={styles.error} accessibilityRole="alert">
          {error}
        </Text>
      ) : null}
      <NotAffiliated />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flexGrow: 1, justifyContent: 'center', padding: 24, gap: 16 },
  title: { fontSize: 32, fontWeight: '700', color: colors.text },
  tagline: { fontSize: 18, color: colors.text },
  points: { gap: 8 },
  point: { fontSize: 15, color: colors.muted },
  hint: { fontSize: 13, color: colors.muted },
  error: { color: colors.danger, fontSize: 14 },
});
