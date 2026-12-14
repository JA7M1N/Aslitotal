import { Link } from 'expo-router';
import { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { fetchHealth } from '@/lib/api';

type State = { kind: 'loading' } | { kind: 'ok'; status: string } | { kind: 'error' };

export default function Home() {
  const [state, setState] = useState<State>({ kind: 'loading' });

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((h) => active && setState({ kind: 'ok', status: h.status }))
      .catch(() => active && setState({ kind: 'error' }));
    return () => {
      active = false;
    };
  }, []);

  const label =
    state.kind === 'loading'
      ? 'API: checking…'
      : state.kind === 'ok'
        ? `API: ${state.status}`
        : 'API: unreachable';

  return (
    <View style={styles.container}>
      <Text style={styles.title}>AsliTotal</Text>
      <Text accessibilityLabel="API status" testID="api-status">
        {label}
      </Text>
      <Link href="/contribute" style={styles.link}>
        Share a checkout screenshot
      </Link>
      <Text style={styles.note}>Not affiliated with any platform.</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 24 },
  title: { fontSize: 28, fontWeight: '700' },
  note: { fontSize: 12, opacity: 0.6 },
  link: { color: '#208AEF', fontSize: 16 },
});
