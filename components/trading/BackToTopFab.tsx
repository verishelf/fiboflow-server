import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import React, { useMemo } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { useTradingTheme } from '@/lib/theme-context';
import type { TradingPalette } from '@/lib/trading-theme';

type Props = {
  visible: boolean;
  onPress: () => void;
  /** Distance from bottom safe area + tab bar (e.g. insets.bottom + 72). */
  bottom: number;
  /** Distance from right screen edge. */
  right?: number;
};

export function BackToTopFab({ visible, onPress, bottom, right = 16 }: Props) {
  const { colors, isDark } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors, isDark), [colors, isDark]);

  if (!visible) {
    return null;
  }

  return (
    <View style={[styles.wrap, { bottom, right }]} pointerEvents="box-none">
      <Pressable
        accessibilityLabel="Back to top"
        accessibilityRole="button"
        onPress={onPress}
        style={({ pressed }) => [styles.fab, pressed && styles.fabPressed]}>
        <MaterialIcons name="keyboard-arrow-up" size={30} color={colors.inverseText} />
      </Pressable>
    </View>
  );
}

function createStyles(c: TradingPalette, isDark: boolean) {
  return StyleSheet.create({
    wrap: {
      position: 'absolute',
      zIndex: 20,
    },
    fab: {
      width: 48,
      height: 48,
      borderRadius: 24,
      backgroundColor: c.inverseBg,
      alignItems: 'center',
      justifyContent: 'center',
      shadowColor: isDark ? '#000000' : '#000000',
      shadowOffset: { width: 0, height: 2 },
      shadowOpacity: isDark ? 0.45 : 0.2,
      shadowRadius: 4,
      elevation: 6,
    },
    fabPressed: {
      opacity: 0.88,
    },
  });
}
