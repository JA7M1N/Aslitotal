import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Linking, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { NotAffiliated } from '@/components/Disclaimer';
import { colors } from '@/components/theme';
import { fetchHealth } from '@/lib/api';
import { recordConsent } from '@/lib/consent';
import { DEFAULT_GRIEVANCE_EMAIL, LEGAL_PAGES, legalUrl } from '@/lib/privacy';
import { useSettings } from '@/state/settings';

type Props = {
  pincode: string | null;
  city: string | null;
  memberships: string[];
  onChangePincode: () => void;
  onChangeMemberships: () => void;
  onOpenVerifications?: () => void;
  onOpenPrivacy?: () => void;
  openUrl?: (url: string) => void;
  grievanceEmail?: string;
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
  onOpenPrivacy = () => router.push('/privacy'),
  openUrl = (u) => void Linking.openURL(u),
  grievanceEmail = DEFAULT_GRIEVANCE_EMAIL,
  health = fetchHealth,
}: Props) {
  const { t } = useTranslation();
  const [apiState, setApiState] = useState<Api>({ kind: 'loading' });
  const analyticsConsent = useSettings((s) => s.analyticsConsent);
  const setAnalyticsConsent = useSettings((s) => s.setAnalyticsConsent);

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
      <View style={styles.toggle}>
        <View style={{ flex: 1 }}>
          <Text style={styles.body}>{t('profile.analytics')}</Text>
          <Text style={styles.muted}>{t('profile.analyticsHint')}</Text>
        </View>
        <Switch
          testID="analytics-consent"
          accessibilityLabel={t('profile.analytics')}
          value={analyticsConsent}
          onValueChange={(on) => {
            setAnalyticsConsent(on);
            recordConsent('analytics', on).catch(() => undefined);
          }}
        />
      </View>
      <Button
        testID="open-privacy"
        variant="secondary"
        label={t('profile.privacy')}
        onPress={onOpenPrivacy}
      />
      <View style={styles.links}>
        {LEGAL_PAGES.map((p) => (
          <Text
            key={p}
            testID={`profile-legal-${p}`}
            style={styles.link}
            accessibilityRole="link"
            onPress={() => openUrl(legalUrl(p))}
          >
            {t(`privacy.page.${p}`).split(':')[0]}
          </Text>
        ))}
      </View>
      <Text style={styles.muted} testID="profile-grievance">
        {t('profile.grievance', { email: grievanceEmail })}
      </Text>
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
  toggle: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  links: { flexDirection: 'row', flexWrap: 'wrap', gap: 16 },
  link: { fontSize: 14, color: colors.accent },
});
