import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { AppState, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { track } from '@/lib/analytics';
import { shouldShowReturnNudge, useActivity } from '@/state/activity';

import { Button } from './Button';
import { colors } from './theme';

/** After a click-out, coming back within 2 hours offers a quick checkout verification. */
function verifyLastQuote(quoteId: string | null) {
  if (quoteId) router.push({ pathname: '/xray/intake', params: { quoteId } });
  else router.push('/xray/intake');
}

export function ReturnNudge({
  onVerify = verifyLastQuote,
}: {
  onVerify?: (quoteId: string | null) => void;
}) {
  const { t } = useTranslation();
  const last = useActivity((s) => s.lastClickOutAt);
  const handled = useActivity((s) => s.nudgeHandledAt);
  const handle = useActivity((s) => s.handleNudge);
  const quoteId = useActivity((s) => s.lastClickQuoteId);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active' && shouldShowReturnNudge(last, handled, Date.now())) {
        setVisible(true);
        track('return_nudge_shown');
      }
    });
    return () => sub.remove();
  }, [last, handled]);

  if (!visible) return null;
  return (
    <View style={styles.banner} accessibilityRole="alert" testID="return-nudge">
      <Text style={styles.text}>{t('nudge.returnTitle')}</Text>
      <View style={styles.row}>
        <Button
          testID="return-nudge-verify"
          label={t('nudge.returnAction')}
          onPress={() => {
            handle();
            setVisible(false);
            track('return_nudge_tapped');
            onVerify(quoteId);
          }}
        />
        <Button
          variant="secondary"
          label={t('nudge.dismiss')}
          onPress={() => {
            handle();
            setVisible(false);
          }}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    position: 'absolute',
    left: 12,
    right: 12,
    bottom: 80,
    backgroundColor: '#fff',
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.accent,
    padding: 14,
    gap: 10,
    elevation: 6,
  },
  text: { fontSize: 16, fontWeight: '600', color: colors.text },
  row: { flexDirection: 'row', gap: 8 },
});
