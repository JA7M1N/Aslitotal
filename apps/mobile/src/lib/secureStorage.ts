/**
 * Keystore-backed storage on Android. expo-secure-store has no web implementation, so the
 * web build (used only for local checks) falls back to AsyncStorage.
 */
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

const web = Platform.OS === 'web';

export const secureStorage = {
  get: (key: string): Promise<string | null> =>
    web ? AsyncStorage.getItem(key) : SecureStore.getItemAsync(key),
  set: (key: string, value: string): Promise<void> =>
    web ? AsyncStorage.setItem(key, value) : SecureStore.setItemAsync(key, value),
  remove: (key: string): Promise<void> =>
    web ? AsyncStorage.removeItem(key) : SecureStore.deleteItemAsync(key),
};
