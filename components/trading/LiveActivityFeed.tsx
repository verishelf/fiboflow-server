import React, { useMemo } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import type { TradingPalette } from '@/lib/trading-theme';
import type { TraderActivityEvent } from '@/lib/types';

import { EquitySparkline } from '@/components/trading/EquitySparkline';
import { useTradingTheme } from '@/lib/theme-context';

export interface LiveActivityFeedProps {
  events: TraderActivityEvent[];
  pollIntervalSec: number;
  width: number;
}

function fmtTime(iso: string | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(11, 19) || '—';
  return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function LiveActivityFeed({ events, pollIntervalSec, width }: LiveActivityFeedProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const series = useMemo(() => {
    const chronological = [...events].reverse();
    return chronological.map((e) => e.equity).filter((x): x is number => typeof x === 'number' && Number.isFinite(x));
  }, [events]);

  return (
    <View>
      <Text style={styles.meta}>
        Server loop · sample every {pollIntervalSec}s · {events.length} points in memory
      </Text>
      <EquitySparkline values={series} width={width} height={56} />
      <ScrollView
        style={styles.scroll}
        nestedScrollEnabled
        showsVerticalScrollIndicator={false}
        showsHorizontalScrollIndicator={false}
        keyboardShouldPersistTaps="handled">
        {events.length === 0 ? (
          <Text style={styles.empty}>No samples yet — wait for the next loop pass.</Text>
        ) : (
          events.map((ev, i) => (
            <View
              key={`${ev.t ?? i}-${i}`}
              style={[styles.row, i > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border }]}>
              <Text style={styles.time}>{fmtTime(ev.t)}</Text>
              <Text style={styles.detail} numberOfLines={3}>
                {ev.signal ? `${ev.signal} · ` : ''}
                {ev.strategy_profile ? `${ev.strategy_profile} · ` : ''}
                {ev.symbol ?? '—'}
                {typeof ev.equity === 'number'
                  ? ` · acct $${ev.equity.toLocaleString(undefined, { maximumFractionDigits: 0 })}`
                  : ''}
                {ev.note ? `\n${ev.note}` : ''}
              </Text>
            </View>
          ))
        )}
      </ScrollView>
    </View>
  );
}

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    meta: {
      color: c.muted,
      fontSize: 12,
      lineHeight: 17,
      marginBottom: 10,
    },
    scroll: { maxHeight: 280, marginTop: 4 },
    empty: { color: c.muted, fontSize: 13, paddingVertical: 8 },
    row: { paddingVertical: 10 },
    time: {
      color: c.mutedLight,
      fontSize: 11,
      fontVariant: ['tabular-nums'],
      marginBottom: 4,
    },
    detail: {
      color: c.textSecondary,
      fontSize: 13,
      lineHeight: 19,
    },
  });
}
