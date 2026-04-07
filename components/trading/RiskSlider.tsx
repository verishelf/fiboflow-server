import Slider from '@react-native-community/slider';
import React, { useMemo } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { useTradingTheme } from '@/lib/theme-context';
import type { TradingPalette } from '@/lib/trading-theme';

export interface RiskSliderProps {
  value: number;
  onChange: (v: number) => void;
  min?: number;
  max?: number;
}

export function RiskSlider({ value, onChange, min = 0.005, max = 0.2 }: RiskSliderProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  return (
    <View style={styles.wrap}>
      <View style={styles.labels}>
        <Text style={styles.title}>Risk per trade</Text>
        <Text style={styles.value}>{(value * 100).toFixed(2)}%</Text>
      </View>
      <Slider
        minimumValue={min}
        maximumValue={max}
        value={value}
        onSlidingComplete={onChange}
        minimumTrackTintColor={colors.inverseBg}
        maximumTrackTintColor={colors.border}
        thumbTintColor={colors.inverseBg}
      />
      <Text style={styles.hint}>Scaled by win rate and drawdown on the server (0.5%–20% cap).</Text>
    </View>
  );
}

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    wrap: {
      marginVertical: 8,
    },
    labels: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      marginBottom: 8,
      alignItems: 'baseline',
    },
    title: {
      color: c.text,
      fontSize: 16,
      fontWeight: '600',
    },
    value: {
      color: c.text,
      fontSize: 17,
      fontWeight: '700',
      letterSpacing: -0.4,
      fontVariant: ['tabular-nums'],
    },
    hint: {
      color: c.muted,
      fontSize: 13,
      marginTop: 8,
      lineHeight: 18,
    },
  });
}
