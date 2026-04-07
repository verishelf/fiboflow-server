import React, { useMemo } from 'react';
import { StyleSheet, Switch, Text, View } from 'react-native';

import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { StrategyToggles } from '@/lib/types';

export interface StrategyToggleProps {
  strategies: StrategyToggles;
  onChange: (next: StrategyToggles) => void;
  /** Screen-level section title (default avoids clashing with “engine modules” on the same screen). */
  heading?: string;
}

const LABELS: Record<keyof StrategyToggles, { title: string; subtitle: string }> = {
  standard: { title: 'Standard', subtitle: 'MA crossover + RSI' },
  fibonacci: { title: 'Fibonacci', subtitle: '38.2% / 50% / 61.8% zones' },
  hybrid: { title: 'Hybrid AI', subtitle: 'Blended probability filter' },
  ai_scanner: {
    title: 'Multi-asset AI scanner',
    subtitle: 'Watchlist scan, Fib + ML ranking — matches AI / AI+ML on Dashboard',
  },
};

export function StrategyToggle({
  strategies,
  onChange,
  heading = 'Core & scanner',
}: StrategyToggleProps) {
  const { colors } = useTradingTheme();
  const st = useMemo(() => createStyles(colors), [colors]);
  const track = useMemo(
    () => ({ false: colors.border, true: colors.inverseBg }) as const,
    [colors],
  );

  const row = (key: keyof StrategyToggles) => (
    <View key={key} style={st.block}>
      <View style={{ flex: 1 }}>
        <Text style={st.title}>{LABELS[key].title}</Text>
        <Text style={st.sub}>{LABELS[key].subtitle}</Text>
      </View>
      <Switch
        value={strategies[key]}
        onValueChange={(v) => {
          const next = { ...strategies, [key]: v };
          if (key === 'hybrid' && v) {
            next.standard = false;
            next.fibonacci = false;
          }
          if ((key === 'standard' || key === 'fibonacci') && v) {
            next.hybrid = false;
          }
          onChange(next);
        }}
        trackColor={track}
        thumbColor={colors.bg}
        ios_backgroundColor={colors.border}
      />
    </View>
  );

  return (
    <View style={st.card}>
      <Text style={st.heading}>{heading}</Text>
      {row('ai_scanner')}
      <View style={st.separator} />
      <Text style={st.subheading}>Classic (single-symbol loop when off)</Text>
      {row('standard')}
      {row('fibonacci')}
      {row('hybrid')}
      <Text style={st.hint}>
        Dashboard “Combined” is Standard + Fibonacci both on. “AI+ML” needs ML enabled on the server.
      </Text>
    </View>
  );
}

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    card: {
      backgroundColor: c.surface,
      borderRadius: TradingRadii.card,
      padding: 18,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      gap: 16,
    },
    heading: {
      color: c.muted,
      fontSize: 11,
      fontWeight: '600',
      letterSpacing: 1,
      textTransform: 'uppercase',
      marginBottom: 4,
    },
    subheading: {
      color: c.textSecondary,
      fontSize: 12,
      fontWeight: '600',
      marginTop: 4,
      marginBottom: -4,
    },
    separator: {
      height: StyleSheet.hairlineWidth,
      backgroundColor: c.border,
      marginVertical: 4,
    },
    block: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 12,
    },
    title: {
      color: c.text,
      fontSize: 16,
      fontWeight: '600',
    },
    sub: {
      color: c.muted,
      fontSize: 13,
      marginTop: 3,
      lineHeight: 18,
    },
    hint: {
      color: c.mutedLight,
      fontSize: 12,
      lineHeight: 17,
      marginTop: 4,
    },
  });
}
