import React, { useMemo } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import type { TradingPalette } from '@/lib/trading-theme';
import type { TraderActivityEvent } from '@/lib/types';

import { EquitySparkline } from '@/components/trading/EquitySparkline';
import { formatAppDateTime } from '@/lib/appDateTime';
import { useTradingTheme } from '@/lib/theme-context';

export interface LiveActivityFeedProps {
  events: TraderActivityEvent[];
  pollIntervalSec: number;
  width: number;
  /** Replaces the default "Server loop · …" meta line when provided. */
  metaLineOverride?: string;
  /** Cap list height (default 280). */
  maxListHeight?: number;
}

/**
 * Cap on rendered events. The server can keep a larger ring of activity in memory, but
 * rendering 100+ rows inside the dashboard ScrollView produced visible jank on every
 * refresh. The feed is "what changed recently" — older entries belong in /trades.
 *
 * We deliberately stay on a ScrollView (not FlatList) because this view lives inside
 * the Dashboard's vertical ScrollView; nested virtualized lists would warn and the
 * parent ScrollView would mount every cell anyway, defeating virtualization.
 */
const FEED_WINDOW = 50;

function rowTime(ev: TraderActivityEvent): string {
  const raw = ev.t ?? ev.stored_at;
  if (!raw) return '—';
  return formatAppDateTime(raw, { withSeconds: true });
}

export function LiveActivityFeed({
  events,
  pollIntervalSec,
  width,
  metaLineOverride,
  maxListHeight = 280,
}: LiveActivityFeedProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors, maxListHeight), [colors, maxListHeight]);

  const series = useMemo(() => {
    const chronological = [...events].reverse();
    return chronological.map((e) => e.equity).filter((x): x is number => typeof x === 'number' && Number.isFinite(x));
  }, [events]);

  const visible = useMemo(() => events.slice(0, FEED_WINDOW), [events]);
  const capped = events.length > FEED_WINDOW;

  const metaLine =
    metaLineOverride ??
    `Server loop · sample every ${pollIntervalSec}s · ${events.length} points in memory${
      capped ? ` · showing latest ${FEED_WINDOW}` : ''
    }`;

  return (
    <View>
      <Text style={styles.meta}>{metaLine}</Text>
      <EquitySparkline values={series} width={width} height={56} />
      <ScrollView
        style={styles.scroll}
        nestedScrollEnabled
        showsVerticalScrollIndicator={false}
        showsHorizontalScrollIndicator={false}
        keyboardShouldPersistTaps="handled">
        {visible.length === 0 ? (
          <Text style={styles.empty}>No samples yet — wait for the next loop pass.</Text>
        ) : (
          visible.map((ev, i) => (
            <View
              key={`${ev.event_id ?? ev.t ?? ev.stored_at ?? i}-${i}`}
              style={[styles.row, i > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border }]}>
              <Text style={styles.time}>{rowTime(ev)}</Text>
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

function createStyles(c: TradingPalette, maxListHeight: number) {
  return StyleSheet.create({
    meta: {
      color: c.muted,
      fontSize: 12,
      lineHeight: 17,
      marginBottom: 10,
    },
    scroll: { maxHeight: maxListHeight, marginTop: 4 },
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
