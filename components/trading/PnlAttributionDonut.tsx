import React, { useMemo } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import Svg, { G, Path } from 'react-native-svg';

import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { ExitReasonAttributionResponse, ExitReasonBucket } from '@/lib/types';

import { EXIT_REASON_LABELS } from './tradeDecision';

export interface PnlAttributionDonutProps {
  data: ExitReasonAttributionResponse | null;
  loading?: boolean;
  size?: number;
}

const REASON_COLORS: Record<string, string> = {
  trail_stop: '#3FF5C4',
  counter_signal: '#00E0FF',
  time_stop: '#FFE066',
  kill_switch: '#FF7AA2',
  bracket_tp: '#5DF4D4',
  bracket_sl: '#FF5C8A',
  manual: '#A3A3A3',
  submit_error: '#737373',
  unknown: '#525252',
};

function reasonColor(reason: string): string {
  return REASON_COLORS[reason] ?? '#888888';
}

function reasonLabel(reason: string): string {
  return (EXIT_REASON_LABELS as Record<string, string>)[reason] ?? reason;
}

function polar(cx: number, cy: number, r: number, deg: number): [number, number] {
  const rad = ((deg - 90) * Math.PI) / 180;
  return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
}

/**
 * Donut arc path between two angles. We render each slice as an annular wedge so
 * negative-PnL reasons can sit alongside positive ones — the slice size is the
 * absolute share of |total| so the user can immediately see "this exit type
 * accounts for 40% of activity", and the per-row legend below tells them
 * whether the contribution was positive or negative.
 */
function arcPath(
  cx: number,
  cy: number,
  rOuter: number,
  rInner: number,
  startDeg: number,
  endDeg: number,
): string {
  const sweep = endDeg - startDeg;
  const largeArc = sweep > 180 ? 1 : 0;
  const [x1, y1] = polar(cx, cy, rOuter, startDeg);
  const [x2, y2] = polar(cx, cy, rOuter, endDeg);
  const [x3, y3] = polar(cx, cy, rInner, endDeg);
  const [x4, y4] = polar(cx, cy, rInner, startDeg);
  return [
    `M ${x1} ${y1}`,
    `A ${rOuter} ${rOuter} 0 ${largeArc} 1 ${x2} ${y2}`,
    `L ${x3} ${y3}`,
    `A ${rInner} ${rInner} 0 ${largeArc} 0 ${x4} ${y4}`,
    'Z',
  ].join(' ');
}

export function PnlAttributionDonut({ data, loading, size = 180 }: PnlAttributionDonutProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const slices = useMemo(() => {
    if (!data?.by_exit_reason?.length) return [];
    const totalAbs = data.by_exit_reason.reduce((acc, b) => acc + Math.abs(b.pnl_sum), 0);
    if (totalAbs <= 1e-9) return [];
    let cursor = 0;
    return data.by_exit_reason
      .filter((b) => Math.abs(b.pnl_sum) > 1e-9)
      .map((b) => {
        const share = Math.abs(b.pnl_sum) / totalAbs;
        const start = cursor * 360;
        cursor += share;
        const end = cursor * 360;
        return { bucket: b, start, end, share };
      });
  }, [data]);

  if (loading) {
    return (
      <View style={[styles.card, styles.center]}>
        <ActivityIndicator color={colors.inverseBg} />
      </View>
    );
  }

  if (!data || data.total_closed_trades === 0 || slices.length === 0) {
    return (
      <View style={styles.card}>
        <Text style={styles.title}>PnL by exit reason</Text>
        <Text style={styles.empty}>
          {data && data.total_closed_trades > 0
            ? 'Closed trades have $0 net PnL across all exit types.'
            : 'No closed trades in this window. Attribution lights up after the first SELL or trailing/time-stop fires.'}
        </Text>
      </View>
    );
  }

  const cx = size / 2;
  const cy = size / 2;
  const rOuter = size / 2 - 4;
  const rInner = size / 2 - 26;

  const totalSign = data.total_pnl >= 0 ? '+' : '−';
  const totalTone = data.total_pnl >= 0 ? colors.profit : colors.loss;

  return (
    <View style={styles.card}>
      <Text style={styles.title}>PnL by exit reason</Text>
      <Text style={styles.subtitle}>
        Closed trades: {data.total_closed_trades} · Net PnL{' '}
        <Text style={{ color: totalTone, fontWeight: '700' }}>
          {totalSign}
          {Math.abs(data.total_pnl).toFixed(2)}
        </Text>
      </Text>

      <View style={styles.body}>
        <Svg width={size} height={size}>
          <G>
            {slices.map((s) => (
              <Path
                key={s.bucket.reason}
                d={arcPath(cx, cy, rOuter, rInner, s.start, s.end)}
                fill={reasonColor(s.bucket.reason)}
                opacity={0.92}
              />
            ))}
          </G>
        </Svg>
        <View style={styles.legend}>
          {data.by_exit_reason
            .filter((b: ExitReasonBucket) => b.trades > 0)
            .slice(0, 8)
            .map((b) => {
              const color = reasonColor(b.reason);
              const sign = b.pnl_sum >= 0 ? '+' : '−';
              const tone = b.pnl_sum >= 0 ? colors.profit : colors.loss;
              return (
                <View key={b.reason} style={styles.legendRow}>
                  <View style={[styles.swatch, { backgroundColor: color }]} />
                  <View style={{ flex: 1 }}>
                    <Text style={styles.legendLabel}>{reasonLabel(b.reason)}</Text>
                    <Text style={styles.legendMeta}>
                      {b.trades} trades · win {(b.win_rate * 100).toFixed(0)}% ·{' '}
                      {(Math.abs(b.pnl_share) * 100).toFixed(0)}% of |PnL|
                    </Text>
                  </View>
                  <Text style={[styles.legendValue, { color: tone }]}>
                    {sign}
                    {Math.abs(b.pnl_sum).toFixed(2)}
                  </Text>
                </View>
              );
            })}
        </View>
      </View>
    </View>
  );
}

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    card: {
      backgroundColor: c.surface,
      borderRadius: TradingRadii.card,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      padding: 16,
      marginBottom: 16,
    },
    center: { alignItems: 'center', justifyContent: 'center', minHeight: 160 },
    title: {
      color: c.text,
      fontSize: 16,
      fontWeight: '700',
      letterSpacing: -0.2,
      marginBottom: 4,
    },
    subtitle: {
      color: c.muted,
      fontSize: 13,
      marginBottom: 12,
    },
    body: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      gap: 14,
    },
    legend: {
      flex: 1,
      minWidth: 0,
    },
    legendRow: {
      flexDirection: 'row',
      alignItems: 'center',
      marginBottom: 8,
    },
    swatch: {
      width: 10,
      height: 10,
      borderRadius: 5,
      marginRight: 8,
    },
    legendLabel: {
      color: c.text,
      fontSize: 13,
      fontWeight: '600',
    },
    legendMeta: {
      color: c.mutedLight,
      fontSize: 11,
      marginTop: 1,
    },
    legendValue: {
      fontSize: 13,
      fontWeight: '700',
      fontVariant: ['tabular-nums'],
      marginLeft: 8,
    },
    empty: {
      color: c.muted,
      fontSize: 13,
      lineHeight: 18,
    },
  });
}
