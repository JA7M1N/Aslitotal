import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import type { PincodeDetails } from '@/lib/api';

import { colors } from './theme';

export const PLATFORM_NAMES: Record<string, string> = {
  blinkit: 'Blinkit',
  zepto: 'Zepto',
  instamart: 'Instamart',
  flipkart_minutes: 'Flipkart Minutes',
  bb_now: 'BB Now',
  amazon_now: 'Amazon Now',
  jiomart: 'JioMart',
  dmart_ready: 'DMart Ready',
};

const STATUS_KEY = {
  serviceable: 'location.statusServiceable',
  unserviceable: 'location.statusUnserviceable',
  unknown: 'location.statusUnknown',
} as const;

export function PlatformChips({ platforms }: { platforms: PincodeDetails['platforms'] }) {
  const { t } = useTranslation();
  return (
    <View style={styles.row} testID="platform-chips">
      {platforms.map((p) => {
        const name = PLATFORM_NAMES[p.platform_id] ?? p.platform_id;
        const status = t(STATUS_KEY[p.status]);
        return (
          <View
            key={p.platform_id}
            style={[styles.chip, p.status === 'unserviceable' && styles.off]}
            accessible
            accessibilityLabel={`${name}: ${status}`}
          >
            <Text style={styles.name}>{name}</Text>
            <Text style={styles.status}>{status}</Text>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: {
    backgroundColor: colors.chipBg,
    borderRadius: 16,
    paddingHorizontal: 12,
    paddingVertical: 6,
    minHeight: 48,
    justifyContent: 'center',
  },
  off: { opacity: 0.5 },
  name: { fontSize: 14, fontWeight: '600', color: colors.text },
  status: { fontSize: 12, color: colors.muted },
});
