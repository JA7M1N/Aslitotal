import * as Location from 'expo-location';
import { useState } from 'react';
import { ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { PlatformChips } from '@/components/PlatformChips';
import { colors } from '@/components/theme';
import { ApiError, getPincode, resolveLocation, type PincodeDetails } from '@/lib/api';
import { isValidPincode, normalisePincode, roundCoord } from '@/lib/pincode';

export type LocationDeps = {
  requestPermission: () => Promise<boolean>;
  currentPosition: () => Promise<{ lat: number; lng: number }>;
  resolve: (lat: number, lng: number) => Promise<{ pincode: string; city: string }>;
  pincodeDetails: (pincode: string) => Promise<PincodeDetails>;
};

export const defaultLocationDeps: LocationDeps = {
  requestPermission: async () =>
    (await Location.requestForegroundPermissionsAsync()).status === 'granted',
  currentPosition: async () => {
    const pos = await Location.getCurrentPositionAsync({
      accuracy: Location.Accuracy.Balanced,
    });
    return { lat: pos.coords.latitude, lng: pos.coords.longitude };
  },
  resolve: resolveLocation,
  pincodeDetails: getPincode,
};

type Props = {
  onConfirm: (pincode: string, city: string) => void;
  initialPincode?: string | null;
  deps?: LocationDeps;
};

type Phase = 'idle' | 'rationale' | 'locating' | 'checking';

export function LocationScreen({ onConfirm, initialPincode, deps = defaultLocationDeps }: Props) {
  const { t } = useTranslation();
  const [phase, setPhase] = useState<Phase>('idle');
  const [pincode, setPincode] = useState(initialPincode ?? '');
  const [error, setError] = useState<string | null>(null);
  const [details, setDetails] = useState<PincodeDetails | null>(null);

  async function check(pin: string) {
    const value = normalisePincode(pin);
    if (!isValidPincode(value)) {
      setError(t('location.invalidPincode'));
      return;
    }
    setPhase('checking');
    setError(null);
    setDetails(null);
    try {
      setDetails(await deps.pincodeDetails(value));
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 404
          ? t('location.unknownPincode')
          : t('location.error'),
      );
    } finally {
      setPhase('idle');
    }
  }

  async function useMyLocation() {
    setPhase('locating');
    setError(null);
    try {
      if (!(await deps.requestPermission())) {
        setError(t('location.denied'));
        setPhase('idle');
        return;
      }
      const pos = await deps.currentPosition();
      const found = await deps.resolve(roundCoord(pos.lat), roundCoord(pos.lng));
      setPincode(found.pincode);
      await check(found.pincode);
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 404 ? t('location.noPincode') : t('location.error'),
      );
      setPhase('idle');
    }
  }

  if (phase === 'rationale') {
    return (
      <View style={styles.container} testID="location-rationale">
        <Text style={styles.title} accessibilityRole="header">
          {t('location.rationaleTitle')}
        </Text>
        <Text style={styles.body}>{t('location.rationaleBody')}</Text>
        <Button testID="allow-location" label={t('location.allow')} onPress={useMyLocation} />
        <Button
          testID="not-now"
          variant="secondary"
          label={t('location.notNow')}
          onPress={() => setPhase('idle')}
        />
      </View>
    );
  }

  const busy = phase === 'locating' || phase === 'checking';
  return (
    <ScrollView contentContainerStyle={styles.container} keyboardShouldPersistTaps="handled">
      <Text style={styles.title} accessibilityRole="header">
        {t('location.title')}
      </Text>
      <Button
        testID="use-my-location"
        label={t('location.useMyLocation')}
        onPress={() => setPhase('rationale')}
        busy={phase === 'locating'}
        disabled={busy}
      />
      <Text style={styles.label} nativeID="pincode-label">
        {t('location.pincodeLabel')}
      </Text>
      <TextInput
        testID="pincode-input"
        accessibilityLabel={t('location.pincodeLabel')}
        accessibilityLabelledBy="pincode-label"
        style={styles.input}
        value={pincode}
        onChangeText={(v) => {
          setPincode(v.replace(/[^0-9]/g, '').slice(0, 6));
          setDetails(null);
          setError(null);
        }}
        placeholder={t('location.pincodePlaceholder')}
        keyboardType="number-pad"
        maxLength={6}
        onSubmitEditing={() => check(pincode)}
      />
      <Button
        testID="check-pincode"
        variant="secondary"
        label={t('location.check')}
        onPress={() => check(pincode)}
        busy={phase === 'checking'}
        disabled={busy}
      />
      {phase === 'locating' ? <Text style={styles.body}>{t('location.locating')}</Text> : null}
      {error ? (
        <Text style={styles.error} accessibilityRole="alert" testID="location-error">
          {error}
        </Text>
      ) : null}
      {details ? (
        <View style={styles.details}>
          <Text style={styles.body}>
            {t('location.availableIn', { city: details.city, pincode: details.pincode })}
          </Text>
          <PlatformChips platforms={details.platforms} />
          <Button
            testID="confirm-location"
            label={t('common.continue')}
            onPress={() => onConfirm(details.pincode, details.city)}
          />
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flexGrow: 1, padding: 24, gap: 14 },
  title: { fontSize: 24, fontWeight: '700', color: colors.text },
  body: { fontSize: 15, color: colors.text },
  label: { fontSize: 14, color: colors.muted, marginTop: 8 },
  input: {
    minHeight: 48,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    paddingHorizontal: 12,
    fontSize: 18,
    letterSpacing: 2,
  },
  error: { color: colors.danger, fontSize: 14 },
  details: { gap: 12, marginTop: 8 },
});
