import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Animated, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { TAB_BAR_CLEARANCE } from '@/lib/tab-safe-area';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, TradingSpacing } from '@/lib/trading-theme';

type ShowFn = (message: string) => void;

const ToastContext = createContext<ShowFn | null>(null);

export function useToast(): ShowFn {
  const t = useContext(ToastContext);
  return useMemo(() => t ?? (() => {}), [t]);
}

function ToastOverlay({ message, onDone }: { message: string; onDone: () => void }) {
  const { colors } = useTradingTheme();
  const insets = useSafeAreaInsets();
  const opacity = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    Animated.timing(opacity, { toValue: 1, duration: 180, useNativeDriver: true }).start();
    const hide = setTimeout(() => {
      Animated.timing(opacity, { toValue: 0, duration: 200, useNativeDriver: true }).start(({ finished }) => {
        if (finished) onDone();
      });
    }, 2200);
    return () => clearTimeout(hide);
  }, [message, onDone, opacity]);

  return (
    <Animated.View
      style={[
        styles.overlay,
        {
          bottom: insets.bottom + TAB_BAR_CLEARANCE - 4,
          opacity,
        },
      ]}
      pointerEvents="none"
      accessibilityLiveRegion="polite"
      importantForAccessibility="yes">
      <View style={[styles.pill, { backgroundColor: colors.text }]}>
        <Text style={[styles.pillText, { color: colors.bg }]} numberOfLines={2}>
          {message}
        </Text>
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  overlay: {
    position: 'absolute',
    left: TradingSpacing.lg,
    right: TradingSpacing.lg,
    zIndex: 2000,
    alignItems: 'center',
  },
  pill: {
    maxWidth: '100%',
    paddingVertical: 12,
    paddingHorizontal: 18,
    borderRadius: TradingRadii.pill,
  },
  pillText: { fontSize: 15, fontWeight: '600', textAlign: 'center' },
});

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toast, setToast] = useState<{ id: number; text: string } | null>(null);
  const idRef = useRef(0);

  const show = useCallback((m: string) => {
    idRef.current += 1;
    setToast({ id: idRef.current, text: m.trim() || 'Saved' });
  }, []);

  return (
    <ToastContext.Provider value={show}>
      {children}
      {toast != null ? (
        <ToastOverlay
          key={toast.id}
          message={toast.text}
          onDone={() => setToast(null)}
        />
      ) : null}
    </ToastContext.Provider>
  );
}
