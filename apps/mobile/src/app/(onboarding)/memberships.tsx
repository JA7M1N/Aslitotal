import { router, useLocalSearchParams } from 'expo-router';

import { track } from '@/lib/analytics';
import { MembershipsScreen } from '@/features/onboarding/MembershipsScreen';
import { useSettings } from '@/state/settings';

export default function MembershipsRoute() {
  const { edit } = useLocalSearchParams<{ edit?: string }>();
  const memberships = useSettings((s) => s.memberships);
  const unknown = useSettings((s) => s.membershipsUnknown);
  const setMemberships = useSettings((s) => s.setMemberships);
  const complete = useSettings((s) => s.completeOnboarding);
  return (
    <MembershipsScreen
      initial={memberships}
      initialUnknown={unknown}
      onSaved={(list, notSure) => {
        setMemberships(list, notSure);
        if (edit) {
          router.back();
        } else {
          complete();
          track('onboarding_completed', { members: list.length });
          router.replace('/compare');
        }
      }}
    />
  );
}
