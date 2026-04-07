import AsyncStorage from '@react-native-async-storage/async-storage';
import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react';

import { darkTradingColors, lightTradingColors, type TradingPalette } from '@/lib/trading-theme';

const STORAGE_KEY = '@fiboflow/dark_mode';

type TradingThemeContextValue = {
  colors: TradingPalette;
  isDark: boolean;
  setDarkMode: (value: boolean) => void;
  hydrated: boolean;
};

const TradingThemeContext = createContext<TradingThemeContextValue | null>(null);

export function TradingThemeProvider({ children }: { children: React.ReactNode }) {
  const [isDark, setIsDark] = useState(false);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const v = await AsyncStorage.getItem(STORAGE_KEY);
        if (!cancelled && v === '1') setIsDark(true);
      } catch {
        /* ignore */
      } finally {
        if (!cancelled) setHydrated(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const setDarkMode = useCallback((value: boolean) => {
    setIsDark(value);
    void AsyncStorage.setItem(STORAGE_KEY, value ? '1' : '0');
  }, []);

  const colors = useMemo(
    () => (isDark ? { ...darkTradingColors } : { ...lightTradingColors }),
    [isDark],
  );

  const value = useMemo(
    () => ({ colors, isDark, setDarkMode, hydrated }),
    [colors, isDark, setDarkMode, hydrated],
  );

  return <TradingThemeContext.Provider value={value}>{children}</TradingThemeContext.Provider>;
}

export function useTradingTheme(): TradingThemeContextValue {
  const ctx = useContext(TradingThemeContext);
  if (!ctx) {
    throw new Error('useTradingTheme must be used within TradingThemeProvider');
  }
  return ctx;
}
