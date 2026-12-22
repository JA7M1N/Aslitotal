import * as Clipboard from 'expo-clipboard';
import { useState } from 'react';
import { Modal, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { colors } from '@/components/theme';
import { track } from '@/lib/analytics';

import { checklistText, linesFor, platformName } from './logic';
import type { QuoteOption } from './types';

type Props = {
  option: QuoteOption | null;
  platform: string | null;
  onOpen: (option: QuoteOption, platform: string) => Promise<void>;
  onClose: () => void;
  copy?: (text: string) => Promise<unknown>;
};

export function ChecklistSheet({
  option,
  platform,
  onOpen,
  onClose,
  copy = Clipboard.setStringAsync,
}: Props) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const visible = option != null && platform != null;
  const name = platform ? platformName(platform) : '';

  async function doCopy() {
    if (!option || !platform) return;
    await copy(checklistText(option, platform));
    setCopied(true);
    track('checklist_copied', { platform });
  }

  async function doOpen() {
    if (!option || !platform) return;
    setBusy(true);
    setError(null);
    try {
      await onOpen(option, platform);
      setCopied(false);
    } catch {
      setError(t('checklist.openFailed', { name }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <View style={styles.backdrop}>
        <View style={styles.sheet} testID="checklist-sheet">
          <Text style={styles.title} accessibilityRole="header">
            {t('checklist.title', { name })}
          </Text>
          <Text style={styles.body}>{t('checklist.body', { name })}</Text>
          <ScrollView style={styles.list}>
            {option && platform
              ? linesFor(option, platform).map((l) => (
                  <Text key={l.product_id} style={styles.item}>
                    {l.qty} x {l.substitute_title ?? l.title}
                  </Text>
                ))
              : null}
          </ScrollView>
          <Button
            testID="copy-list"
            variant="secondary"
            label={copied ? t('checklist.copied') : t('checklist.copy')}
            onPress={doCopy}
          />
          <Button
            testID="open-platform"
            label={t('checklist.open', { name })}
            onPress={doOpen}
            busy={busy}
          />
          <Button variant="secondary" label={t('checklist.cancel')} onPress={onClose} />
          {error ? (
            <Text style={styles.error} accessibilityRole="alert">
              {error}
            </Text>
          ) : null}
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.35)' },
  sheet: {
    backgroundColor: '#fff',
    borderTopLeftRadius: 16,
    borderTopRightRadius: 16,
    padding: 20,
    gap: 10,
    maxHeight: '85%',
  },
  title: { fontSize: 20, fontWeight: '700', color: colors.text },
  body: { fontSize: 15, color: colors.muted },
  list: { maxHeight: 280 },
  item: { fontSize: 16, color: colors.text, paddingVertical: 4 },
  error: { color: colors.danger, fontSize: 14 },
});
