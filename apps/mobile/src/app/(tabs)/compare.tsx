import { useQuery } from '@tanstack/react-query';

import { NotInCityScreen } from '@/features/launch/NotInCityScreen';
import { SearchScreen } from '@/features/search/SearchScreen';
import { fetchLaunchConfig, isCityLive } from '@/lib/launch';
import { useSettings } from '@/state/settings';

export default function CompareTab() {
  const pincode = useSettings((s) => s.pincode);
  const city = useSettings((s) => s.city);
  const launch = useQuery({
    queryKey: ['launch'],
    queryFn: fetchLaunchConfig,
    staleTime: 6 * 60 * 60 * 1000,
  });
  if (pincode && !isCityLive(city, launch.data)) {
    return <NotInCityScreen pincode={pincode} city={city} />;
  }
  return <SearchScreen pincode={pincode} />;
}
