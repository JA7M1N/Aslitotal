import { getLocales } from 'expo-localization';
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

import en from './en.json';
import hi from './hi.json';

export const resources = { en: { translation: en }, hi: { translation: hi } } as const;

function deviceLanguage(): 'en' | 'hi' {
  try {
    return getLocales()[0]?.languageCode === 'hi' ? 'hi' : 'en';
  } catch {
    return 'en';
  }
}

if (!i18n.isInitialized) {
  // eslint-disable-next-line import/no-named-as-default-member
  void i18n.use(initReactI18next).init({
    resources,
    lng: deviceLanguage(),
    fallbackLng: 'en',
    returnEmptyString: false, // Hindi keys are stubbed for now and fall back to English
    interpolation: { escapeValue: false },
  });
}

export default i18n;
