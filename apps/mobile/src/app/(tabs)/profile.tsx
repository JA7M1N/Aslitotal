import { router } from 'expo-router';

import { ProfileScreen } from '@/features/ProfileScreen';
import { useSettings } from '@/state/settings';

export default function ProfileTab() {
  const pincode = useSettings((s) => s.pincode);
  const city = useSettings((s) => s.city);
  const memberships = useSettings((s) => s.memberships);
  return (
    <ProfileScreen
      pincode={pincode}
      city={city}
      memberships={memberships}
      onChangePincode={() => router.push({ pathname: '/location', params: { edit: '1' } })}
      onChangeMemberships={() => router.push({ pathname: '/memberships', params: { edit: '1' } })}
    />
  );
}
