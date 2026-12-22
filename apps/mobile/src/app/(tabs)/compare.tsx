import { SearchScreen } from '@/features/search/SearchScreen';
import { useSettings } from '@/state/settings';

export default function CompareTab() {
  const pincode = useSettings((s) => s.pincode);
  return <SearchScreen pincode={pincode} />;
}
