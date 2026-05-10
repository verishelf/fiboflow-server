import React, { useMemo } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { formatAppDateTime } from '@/lib/appDateTime';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { TradeRow } from '@/lib/types';

import { decisionAsPayload, ENTRY_REASON_LABELS, EXIT_REASON_LABELS } from './tradeDecision';

function num(v: number | string | null | undefined): number | null {
  if (v === null || v === undefined) return null;
  const n = typeof v === 'string' ? parseFloat(v) : v;
  return Number.isFinite(n) ? n : null;
}

export interface TradeCardProps {
  trade: TradeRow;
  onPress?: (trade: TradeRow) => void;
}

function TradeCardInner({ trade, onPress }: TradeCardProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const pnl = num(trade.pnl);
  const pnlTone = pnl === null ? colors.muted : pnl >= 0 ? colors.profit : colors.loss;

  /**
   * Promote the raw decision blob to the structured shape the chips expect.
   * Memoize on identity so list re-renders triggered by parent state (filter
   * changes / refresh) don't re-stringify or re-parse on every visible card.
   */
  const decision = useMemo(() => decisionAsPayload(trade.decision_json), [trade.decision_json]);

  const sideUp = (trade.side || '').toUpperCase();

  const entryLabel = decision?.entry_reason
    ? ENTRY_REASON_LABELS[decision.entry_reason as keyof typeof ENTRY_REASON_LABELS] ??
      String(decision.entry_reason)
    : null;
  const exitLabel = decision?.exit_reason
    ? EXIT_REASON_LABELS[decision.exit_reason as keyof typeof EXIT_REASON_LABELS] ??
      String(decision.exit_reason)
    : null;

  const inner = (
    <View style={styles.card}>
      <View style={styles.row}>
        <Text style={styles.symbol}>{trade.symbol}</Text>
        <Text style={[styles.side, sideUp === 'BUY' ? styles.buy : styles.sell]}>{sideUp}</Text>
      </View>
      <View style={styles.row}>
        <Text style={styles.meta}>{trade.strategy}</Text>
        <Text style={styles.meta}>{trade.paper_or_live.toUpperCase()}</Text>
      </View>
      {trade.created_at ? (
        <Text style={styles.date}>{formatAppDateTime(trade.created_at)}</Text>
      ) : null}
      <View style={styles.row}>
        <Text style={styles.detail}>Qty {String(trade.qty ?? '—')}</Text>
        <Text style={styles.detail}>@{trade.price != null ? String(trade.price) : '—'}</Text>
      </View>
      <Text style={[styles.pnl, { color: pnlTone }]}>PnL {pnl !== null ? pnl.toFixed(2) : '—'}</Text>

      {decision ? (
        <View style={styles.chipRow}>
          {entryLabel ? (
            <View style={[styles.chip, styles.chipPrimary]}>
              <Text style={[styles.chipText, { color: colors.inverseText }]}>{entryLabel}</Text>
            </View>
          ) : null}
          {exitLabel ? (
            <View style={[styles.chip, styles.chipSecondary]}>
              <Text style={[styles.chipText, { color: colors.text }]}>{exitLabel}</Text>
            </View>
          ) : null}
          {decision.regime ? (
            <View style={styles.chip}>
              <Text style={[styles.chipText, { color: colors.text }]}>{String(decision.regime)}</Text>
            </View>
          ) : null}
          {decision.mtf_ok != null ? (
            <View style={styles.chip}>
              <Text
                style={[
                  styles.chipText,
                  { color: decision.mtf_ok ? colors.profit : colors.loss },
                ]}>
                MTF {decision.mtf_ok ? 'OK' : 'FAIL'}
              </Text>
            </View>
          ) : null}
          {decision.confidence != null ? (
            <View style={styles.chip}>
              <Text style={[styles.chipText, { color: colors.text }]}>
                conf {Number(decision.confidence).toFixed(0)}%
              </Text>
            </View>
          ) : null}
          {decision.submit_error ? (
            <View style={styles.chip}>
              <Text style={[styles.chipText, { color: colors.loss }]}>error</Text>
            </View>
          ) : null}
        </View>
      ) : null}

      {onPress ? <Text style={styles.tapHint}>Tap for full attribution + chart</Text> : null}
    </View>
  );

  const a11yLabel = `${trade.symbol} ${sideUp}, ${trade.strategy}, ${String(trade.paper_or_live ?? '')}. PnL ${
    pnl != null ? pnl.toFixed(2) : 'unknown'
  }`;

  if (!onPress) return inner;
  return (
    <Pressable
      onPress={() => onPress(trade)}
      style={({ pressed }) => ({ opacity: pressed ? 0.85 : 1 })}
      accessibilityRole="button"
      accessibilityLabel={a11yLabel}
      accessibilityHint="Opens full trade details and chart">
      {inner}
    </Pressable>
  );
}

/**
 * Memoize on the trade reference + onPress identity. Trades list rebuilds on every refresh,
 * so without `React.memo` every visible card re-renders even if the underlying row didn't change.
 */
export const TradeCard = React.memo(
  TradeCardInner,
  (prev, next) => prev.trade === next.trade && prev.onPress === next.onPress,
);

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    card: {
      backgroundColor: c.surface,
      borderRadius: TradingRadii.card,
      padding: 16,
      marginBottom: 10,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
    },
    row: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
      marginBottom: 6,
    },
    symbol: {
      color: c.text,
      fontSize: 17,
      fontWeight: '600',
      letterSpacing: -0.3,
    },
    side: {
      fontSize: 12,
      fontWeight: '700',
      letterSpacing: 0.8,
    },
    buy: { color: c.profit },
    sell: { color: c.loss },
    meta: {
      color: c.muted,
      fontSize: 13,
      textTransform: 'capitalize',
    },
    date: {
      color: c.mutedLight,
      fontSize: 12,
      marginBottom: 4,
    },
    detail: {
      color: c.textSecondary,
      fontSize: 13,
    },
    pnl: {
      marginTop: 8,
      fontSize: 15,
      fontWeight: '600',
      letterSpacing: -0.2,
    },
    chipRow: {
      marginTop: 10,
      flexDirection: 'row',
      flexWrap: 'wrap',
    },
    chip: {
      paddingHorizontal: 8,
      paddingVertical: 4,
      borderRadius: 999,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      marginRight: 6,
      marginBottom: 6,
      backgroundColor: c.surface,
    },
    chipPrimary: { backgroundColor: c.inverseBg, borderColor: c.inverseBg },
    chipSecondary: { backgroundColor: c.surface2, borderColor: c.border },
    chipText: { fontSize: 11, fontWeight: '600', letterSpacing: 0.2 },
    tapHint: {
      marginTop: 8,
      color: c.mutedLight,
      fontSize: 11,
    },
  });
}
