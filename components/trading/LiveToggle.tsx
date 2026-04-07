import React, { useMemo } from 'react';
import { StyleSheet, Switch, Text, View } from 'react-native';

import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';

export interface LiveToggleProps {
  value: boolean;
  onChange: (live: boolean) => void;
  /** True when server has live Alpaca keys (user may turn on live). */
  eligible: boolean;
  minWinRate: number;
  maxDrawdown: number;
}

export function LiveToggle({
  value,
  onChange,
  eligible,
  minWinRate,
  maxDrawdown,
}: LiveToggleProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);
  const track = useMemo(
    () => ({ false: colors.border, true: colors.inverseBg }) as const,
    [colors],
  );

  return (
    <View style={styles.card}>
      <View style={styles.row}>
        <View style={{ flex: 1 }}>
          <Text style={styles.title}>Live trading</Text>
          <Text style={styles.sub}>
            When on, orders use your live Alpaca account (requires live API keys on the server).
          </Text>
        </View>
        <Switch
          value={value}
          onValueChange={(v) => {
            if (v && !eligible) return;
            onChange(v);
          }}
          trackColor={track}
          thumbColor={colors.bg}
          ios_backgroundColor={colors.border}
        />
      </View>
      <Text style={styles.rule}>
        Paper win rate / drawdown / min-trade stats (≥{(minWinRate * 100).toFixed(0)}% win, drawdown ≤
        {(maxDrawdown * 100).toFixed(0)}%) are informational only — they do not block live routing.
      </Text>
      {!eligible && !value ? (
        <Text style={styles.warn}>Live switch disabled until live API keys are set on the server.</Text>
      ) : null}
      {value ? <Text style={styles.danger}>Real capital at risk. Confirm keys and strategy in Alpaca.</Text> : null}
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
      gap: 10,
    },
    row: {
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
      marginTop: 4,
      lineHeight: 18,
    },
    rule: {
      color: c.muted,
      fontSize: 13,
      lineHeight: 20,
    },
    warn: {
      color: c.textSecondary,
      fontSize: 13,
      fontWeight: '600',
    },
    danger: {
      color: c.text,
      fontSize: 13,
      fontWeight: '600',
    },
  });
}
