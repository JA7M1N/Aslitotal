import { router, useLocalSearchParams } from 'expo-router';

import { LocationScreen } from '@/features/onboarding/LocationScreen';
import { useSettings } from '@/state/settings';

export default function LocationRoute() {
  const { edit } = useLocalSearchParams<{ edit?: string }>();
  const pincode = useSettings((s) => s.pincode);
  const setLocation = useSettings((s) => s.setLocation);
  return (
    <LocationScreen
      initialPincode={pincode}
      onConfirm={(pin, city) => {
        setLocation(pin, city);
        if (edit) router.back();
        else router.push('/memberships');
      }}
    />
  );
}
