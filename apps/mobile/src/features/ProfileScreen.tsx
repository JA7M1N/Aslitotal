import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { ScrollView, StyleSheet, Text } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';
import { fetchHealth } from '@/lib/api';

type Props = {
  pincode: string | null;
  city: string | null;
  memberships: string[];
  onChangePincode: () => void;
  onChangeMemberships: () => void;
  onOpenVerifications?: () => void;
  health?: () => Promise<{ status: string }>;
};

type Api = { kind: 'loading' } | { kind: 'ok'; status: string } | { kind: 'error' };

export function ProfileScreen({
  pincode,
  city,
  memberships,
  onChangePincode,
  onChangeMemberships,
  onOpenVerifications = () => router.push('/verifications'),
  health = fetchHealth,
}: Props) {
  const { t } = useTranslation();
  const [apiState, setApiState] = useState<Api>({ kind: 'loading' });

  useEffect(() => {
    let active = true;
    health()
      .then((h) => active && setApiState({ kind: 'ok', status: h.status }))
      .catch(() => active && setApiState({ kind: 'error' }));
    return () => {
      active = false;
    };
  }, [health]);

  const apiLabel =
    apiState.kind === 'loading'
      ? t('profile.apiChecking')
      : apiState.kind === 'ok'
        ? t('profile.apiOk', { status: apiState.status })
        : t('profile.apiDown');

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text style={styles.body} testID="profile-pincode">
        {pincode
          ? `${t('profile.pincode', { pincode })}${city ? `, ${city}` : ''}`
          : t('profile.noPincode')}
      </Text>
      <Button
        testID="change-pincode"
        variant="secondary"
        label={t('profile.changePincode')}
        onPress={onChangePincode}
      />
      <Text style={styles.body}>
        {t('profile.memberships')}:{' '}
        {memberships.length ? memberships.map((m) => t(`memberships.${m}`)).join(', ') : '–'}
      </Text>
      <Button
        testID="change-memberships"
        variant="secondary"
        label={t('profile.memberships')}
        onPress={onChangeMemberships}
      />
      <Button
        testID="open-verifications"
        variant="secondary"
        label={t('profile.verifications')}
        onPress={onOpenVerifications}
      />
      <Text style={styles.muted} accessibilityLabel="API status" testID="api-status">
        {apiLabel}
      </Text>
      <NotAffiliated />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: 24, gap: 14 },
  body: { fontSize: 16, color: colors.text },
  muted: { fontSize: 13, color: colors.muted },
});
