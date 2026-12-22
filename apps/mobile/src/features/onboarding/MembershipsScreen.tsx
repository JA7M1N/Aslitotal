import { useState } from 'react';
import { ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { colors } from '@/components/theme';
import { saveMemberships, type Membership } from '@/lib/api';

export const MEMBERSHIP_OPTIONS = ['zepto_club', 'swiggy_one', 'amazon_prime'] as const;

type Props = {
  initial?: Membership[];
  initialUnknown?: boolean;
  onSaved: (memberships: Membership[], unknown: boolean) => void;
  save?: (memberships: Membership[]) => Promise<void>;
};

export function MembershipsScreen({
  initial = [],
  initialUnknown = false,
  onSaved,
  save = saveMemberships,
}: Props) {
  const { t } = useTranslation();
  const [selected, setSelected] = useState<Set<Membership>>(new Set(initial));
  const [notSure, setNotSure] = useState(initialUnknown);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toggle(m: Membership, on: boolean) {
    const next = new Set(selected);
    if (on) next.add(m);
    else next.delete(m);
    setSelected(next);
    if (on) setNotSure(false);
  }

  async function submit() {
    const list = notSure ? [] : MEMBERSHIP_OPTIONS.filter((m) => selected.has(m));
    setBusy(true);
    setError(null);
    try {
      await save(list);
      onSaved(list, notSure);
    } catch {
      setError(t('memberships.saveFailed'));
      onSaved(list, notSure); // keep going; the choice is stored on the device
    } finally {
      setBusy(false);
    }
  }

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text style={styles.title} accessibilityRole="header">
        {t('memberships.title')}
      </Text>
      <Text style={styles.body}>{t('memberships.body')}</Text>
      {MEMBERSHIP_OPTIONS.map((m) => (
        <View key={m} style={styles.row}>
          <Text style={styles.label}>{t(`memberships.${m}`)}</Text>
          <Switch
            testID={`membership-${m}`}
            accessibilityLabel={t(`memberships.${m}`)}
            value={!notSure && selected.has(m)}
            onValueChange={(on) => toggle(m, on)}
          />
        </View>
      ))}
      <View style={styles.row}>
        <View style={styles.flex}>
          <Text style={styles.label}>{t('memberships.notSure')}</Text>
          <Text style={styles.hint}>{t('memberships.notSureHint')}</Text>
        </View>
        <Switch
          testID="membership-not-sure"
          accessibilityLabel={t('memberships.notSure')}
          value={notSure}
          onValueChange={(on) => {
            setNotSure(on);
            if (on) setSelected(new Set());
          }}
        />
      </View>
      <Button
        testID="save-memberships"
        label={t('memberships.save')}
        onPress={submit}
        busy={busy}
      />
      {error ? (
        <Text style={styles.error} accessibilityRole="alert">
          {error}
        </Text>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flexGrow: 1, padding: 24, gap: 14 },
  title: { fontSize: 24, fontWeight: '700', color: colors.text },
  body: { fontSize: 15, color: colors.muted },
  row: {
    minHeight: 48,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
  },
  flex: { flex: 1 },
  label: { fontSize: 17, color: colors.text },
  hint: { fontSize: 13, color: colors.muted },
  error: { color: colors.danger, fontSize: 14 },
});
