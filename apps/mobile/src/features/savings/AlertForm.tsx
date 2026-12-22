import { useState } from 'react';
import { StyleSheet, Text, TextInput, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { colors } from '@/components/theme';

import { rupeesInputToPaise } from './logic';

/** "Tell me when it's below ₹__" on the product screen. */
export function AlertForm({
  onCreate,
  suggestedPaise,
}: {
  onCreate: (targetPaise: number) => Promise<void>;
  suggestedPaise?: number | null;
}) {
  const { t } = useTranslation();
  const [text, setText] = useState(suggestedPaise ? String(Math.floor(suggestedPaise / 100)) : '');
  const [state, setState] = useState<'idle' | 'busy' | 'done' | 'error'>('idle');
  const target = rupeesInputToPaise(text);
  return (
    <View style={styles.box}>
      <Text style={styles.label}>{t('savings.alertPrompt')}</Text>
      <View style={styles.row}>
        <Text style={styles.label}>₹</Text>
        <TextInput
          value={text}
          onChangeText={(v) => {
            setText(v);
            setState('idle');
          }}
          keyboardType="decimal-pad"
          style={styles.input}
          accessibilityLabel={t('savings.alertPrompt')}
          testID="alert-target"
        />
        <Button
          testID="create-alert"
          label={t('savings.setAlert')}
          busy={state === 'busy'}
          onPress={async () => {
            if (target === null) return;
            setState('busy');
            try {
              await onCreate(target);
              setState('done');
            } catch {
              setState('error');
            }
          }}
        />
      </View>
      {state === 'done' ? (
        <Text style={styles.ok} testID="alert-created">
          {t('savings.alertSet')}
        </Text>
      ) : null}
      {state === 'error' ? <Text style={styles.err}>{t('savings.alertFailed')}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { gap: 6, marginTop: 8 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  label: { fontSize: 15, color: colors.text },
  input: {
    flex: 1,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 8,
    fontSize: 16,
  },
  ok: { color: colors.ok },
  err: { color: colors.danger },
});
