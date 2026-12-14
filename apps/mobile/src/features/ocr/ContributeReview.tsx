/** Shows the REDACTED text that will be uploaded, asks for consent, and offers image opt-in. */
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';

import type { OcrBlock } from './types';

export type ReviewChoice = { consentGiven: boolean; sendImage: boolean };

type Props = {
  blocks: readonly OcrBlock[];
  hasConsent: boolean;
  busy?: boolean;
  onSubmit: (choice: ReviewChoice) => void;
  onCancel: () => void;
};

export function ContributeReview({ blocks, hasConsent, busy, onSubmit, onCancel }: Props) {
  const [consent, setConsent] = useState(hasConsent);
  const [sendImage, setSendImage] = useState(false);
  const canSubmit = consent && !busy && blocks.length > 0;

  return (
    <View style={styles.container}>
      <Text style={styles.heading}>This is exactly what will be sent</Text>
      <Text style={styles.help}>
        Phone numbers, emails, order IDs and your address were removed on this phone.
      </Text>
      <ScrollView style={styles.preview} testID="redacted-preview">
        {blocks.map((b, i) => (
          <Text key={i} style={styles.line}>
            {b.text}
          </Text>
        ))}
      </ScrollView>

      {!hasConsent && (
        <View style={styles.row}>
          <Switch
            value={consent}
            onValueChange={setConsent}
            accessibilityLabel="Consent to contribute prices"
            testID="consent-switch"
          />
          <Text style={styles.rowText}>
            I agree to share these prices and fees so AsliTotal can show accurate totals. You can
            withdraw this any time in Settings.
          </Text>
        </View>
      )}

      <View style={styles.row}>
        <Switch
          value={sendImage}
          onValueChange={setSendImage}
          accessibilityLabel="Send image to improve accuracy"
          testID="image-switch"
        />
        <Text style={styles.rowText}>
          Send image to improve accuracy (optional; deleted within 7 days)
        </Text>
      </View>

      <View style={styles.actions}>
        <Pressable onPress={onCancel} accessibilityRole="button" style={styles.secondary}>
          <Text>Cancel</Text>
        </Pressable>
        <Pressable
          onPress={() => onSubmit({ consentGiven: consent, sendImage })}
          disabled={!canSubmit}
          accessibilityRole="button"
          accessibilityState={{ disabled: !canSubmit }}
          style={[styles.primary, !canSubmit && styles.disabled]}
          testID="submit"
        >
          <Text style={styles.primaryText}>{busy ? 'Sending…' : 'Contribute'}</Text>
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, gap: 12, padding: 16 },
  heading: { fontSize: 18, fontWeight: '700' },
  help: { fontSize: 13, opacity: 0.7 },
  preview: { flex: 1, borderWidth: 1, borderColor: '#ccc', borderRadius: 8, padding: 8 },
  line: { fontFamily: 'monospace', fontSize: 13 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  rowText: { flex: 1, fontSize: 13 },
  actions: { flexDirection: 'row', justifyContent: 'flex-end', gap: 12 },
  primary: {
    backgroundColor: '#208AEF',
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 8,
  },
  primaryText: { color: 'white', fontWeight: '600' },
  secondary: { paddingHorizontal: 16, paddingVertical: 10 },
  disabled: { opacity: 0.4 },
});
