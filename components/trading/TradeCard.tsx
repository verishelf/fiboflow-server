import React, { useMemo } from 'react';
import { Platform, StyleSheet, Text, View } from 'react-native';

import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { TradeRow } from '@/lib/types';

function num(v: number | string | null | undefined): number | null {
  if (v === null || v === undefined) return null;
  const n = typeof v === 'string' ? parseFloat(v) : v;
  return Number.isFinite(n) ? n : null;
}

export interface TradeCardProps {
  trade: TradeRow;
}

export function TradeCard({ trade }: TradeCardProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const pnl = num(trade.pnl);
  const pnlTone =
    pnl === null ? colors.muted : pnl >= 0 ? colors.profit : colors.loss;

  const attribution =
    trade.decision_json && typeof trade.decision_json === 'object'
      ? JSON.stringify(trade.decision_json).slice(0, 420)
      : null;

  return (
    <View style={styles.card}>
      <View style={styles.row}>
        <Text style={styles.symbol}>{trade.symbol}</Text>
        <Text style={[styles.side, trade.side === 'BUY' ? styles.buy : styles.sell]}>{trade.side}</Text>
      </View>
      <View style={styles.row}>
        <Text style={styles.meta}>{trade.strategy}</Text>
        <Text style={styles.meta}>{trade.paper_or_live.toUpperCase()}</Text>
      </View>
      {trade.created_at ? <Text style={styles.date}>{trade.created_at}</Text> : null}
      <View style={styles.row}>
        <Text style={styles.detail}>Qty {String(trade.qty ?? '—')}</Text>
        <Text style={styles.detail}>@{trade.price != null ? String(trade.price) : '—'}</Text>
      </View>
      <Text style={[styles.pnl, { color: pnlTone }]}>PnL {pnl !== null ? pnl.toFixed(2) : '—'}</Text>
      {attribution ? (
        <Text style={styles.attribution} numberOfLines={4} selectable>
          Attribution: {attribution}
        </Text>
      ) : null}
    </View>
  );
}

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
    buy: { color: c.text },
    sell: { color: c.muted },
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
    attribution: {
      marginTop: 10,
      fontSize: 11,
      color: c.mutedLight,
      lineHeight: 15,
      fontFamily: Platform.select({ ios: 'Menlo', default: 'monospace' }),
    },
  });
}
