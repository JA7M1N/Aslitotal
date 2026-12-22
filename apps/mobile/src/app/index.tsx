import { Redirect } from 'expo-router';
import { ActivityIndicator, View } from 'react-native';

import { useSettings } from '@/state/settings';
import { useHydrated } from '@/state/useHydrated';

export default function Index() {
  const hydrated = useHydrated();
  const onboarded = useSettings((s) => s.onboarded);
  const pincode = useSettings((s) => s.pincode);
  if (!hydrated) {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
        <ActivityIndicator />
      </View>
    );
  }
  return <Redirect href={onboarded && pincode ? '/compare' : '/welcome'} />;
}
