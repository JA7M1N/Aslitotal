import { Tabs } from 'expo-router';
import { useTranslation } from 'react-i18next';

export default function TabsLayout() {
  const { t } = useTranslation();
  const tab = (key: 'compare' | 'xray' | 'savings' | 'profile') => ({
    title: t(`tabs.${key}`),
    tabBarAccessibilityLabel: t(`tabs.${key}`),
    tabBarIcon: () => null,
    tabBarLabelStyle: { fontSize: 14 },
  });
  return (
    <Tabs screenOptions={{ tabBarStyle: { minHeight: 56 } }}>
      <Tabs.Screen name="compare" options={tab('compare')} />
      <Tabs.Screen name="xray" options={tab('xray')} />
      <Tabs.Screen name="savings" options={tab('savings')} />
      <Tabs.Screen name="profile" options={tab('profile')} />
    </Tabs>
  );
}
