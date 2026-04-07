import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  FlatList,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { TradeCard } from '@/components/trading/TradeCard';
import { getTrades } from '@/lib/api';
import { useFocusRefresh, useRefreshOnAppActive } from '@/lib/sync-hooks';
import { useTabScreenBottomPadding } from '@/lib/tab-safe-area';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { PaperOrLive, TradeRow } from '@/lib/types';

/** Includes AI auto-trader strategy ids returned by the server (see ai_cycle.py). */
const STRATS = [
  'all',
  'standard',
  'fibonacci',
  'hybrid',
  'combined',
  'AI_SCANNER',
  'AI_ML_HYBRID',
] as const;
type StratFilter = (typeof STRATS)[number];
const MODES: (PaperOrLive | 'all')[] = ['all', 'paper', 'live'];

function stratChipLabel(s: StratFilter): string {
  if (s === 'all') return 'All';
  if (s === 'standard') return 'Standard';
  if (s === 'fibonacci') return 'Fibonacci';
  if (s === 'hybrid') return 'Hybrid';
  if (s === 'combined') return 'Combined';
  if (s === 'AI_SCANNER') return 'AI';
  if (s === 'AI_ML_HYBRID') return 'AI+ML';
  return s;
}

function modeChipLabel(m: (typeof MODES)[number]): string {
  if (m === 'all') return 'All';
  return m === 'paper' ? 'Paper' : 'Live';
}

function createTradesStyles(c: TradingPalette) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.bg, paddingHorizontal: 20 },
    title: {
      color: c.text,
      fontSize: 34,
      fontWeight: '700',
      letterSpacing: -0.5,
    },
    sub: {
      marginTop: 2,
      color: c.muted,
      fontSize: 13,
      lineHeight: 16,
    },
    chipToolbar: {
      marginTop: 8,
      marginBottom: 4,
      minHeight: 76,
      justifyContent: 'center',
      backgroundColor: c.bg,
      zIndex: 10,
      elevation: 8,
    },
    chipStripScroll: {
      width: '100%',
      minHeight: 70,
      maxHeight: 76,
    },
    chipStrip: {
      flexDirection: 'row',
      alignItems: 'center',
      flexWrap: 'nowrap',
      paddingVertical: 8,
      paddingRight: 4,
      minHeight: 70,
    },
    stripLabel: {
      flexShrink: 0,
      fontSize: 12,
      fontWeight: '700',
      color: c.textSecondary,
      marginRight: 4,
      textTransform: 'uppercase',
      letterSpacing: 0.5,
    },
    stripDivider: {
      flexShrink: 0,
      width: StyleSheet.hairlineWidth,
      alignSelf: 'stretch',
      minHeight: 20,
      backgroundColor: c.border,
      marginHorizontal: 4,
    },
    chip: {
      flexShrink: 0,
      alignSelf: 'center',
      paddingHorizontal: 12,
      paddingVertical: 6,
      borderRadius: TradingRadii.pill,
      borderWidth: 2,
      borderColor: 'transparent',
      backgroundColor: c.bg,
      marginRight: 4,
    },
    chipOn: {
      borderColor: c.inverseBg,
      backgroundColor: c.bg,
    },
    chipText: {
      fontSize: 14,
      fontWeight: '600',
      color: c.text,
      includeFontPadding: false,
    },
    chipTextOn: { fontWeight: '700' },
    list: { flex: 1 },
    empty: { color: c.muted, marginTop: 24, textAlign: 'center', fontSize: 15 },
  });
}

export default function TradesScreen() {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createTradesStyles(colors), [colors]);

  const scrollBottom = useTabScreenBottomPadding();

  const [items, setItems] = useState<TradeRow[]>([]);
  const [strat, setStrat] = useState<(typeof STRATS)[number]>('all');
  const [mode, setMode] = useState<(typeof MODES)[number]>('all');
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getTrades({
        strategy: strat === 'all' ? undefined : strat,
        paper_or_live: mode === 'all' ? undefined : mode,
        limit: 500,
      });
      setItems(Array.isArray(data) ? data : []);
    } catch {
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [strat, mode]);

  useEffect(() => {
    load();
  }, [load]);

  useFocusRefresh(load);
  useRefreshOnAppActive(load);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <Text style={styles.title}>Trades</Text>
      <Text style={styles.sub} numberOfLines={2}>
        Filter by strategy and paper or live. Pull the list to refresh.
      </Text>

      <View style={styles.chipToolbar}>
        <ScrollView
          horizontal
          style={styles.chipStripScroll}
          showsHorizontalScrollIndicator={false}
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
          removeClippedSubviews={false}
          contentContainerStyle={styles.chipStrip}>
          <Text style={styles.stripLabel}>Strategy</Text>
          {STRATS.map((s) => (
            <TouchableOpacity
              key={s}
              activeOpacity={0.85}
              style={[styles.chip, strat === s && styles.chipOn]}
              onPress={() => setStrat(s)}>
              <Text style={[styles.chipText, strat === s && styles.chipTextOn]}>{stratChipLabel(s)}</Text>
            </TouchableOpacity>
          ))}
          <View style={styles.stripDivider} />
          <Text style={styles.stripLabel}>Mode</Text>
          {MODES.map((m) => (
            <TouchableOpacity
              key={m}
              activeOpacity={0.85}
              style={[styles.chip, mode === m && styles.chipOn]}
              onPress={() => setMode(m)}>
              <Text style={[styles.chipText, mode === m && styles.chipTextOn]}>{modeChipLabel(m)}</Text>
            </TouchableOpacity>
          ))}
        </ScrollView>
      </View>

      <FlatList
        style={styles.list}
        showsVerticalScrollIndicator={false}
        showsHorizontalScrollIndicator={false}
        data={items}
        removeClippedSubviews={false}
        initialNumToRender={24}
        keyExtractor={(it, index) => {
          if (it.id != null && String(it.id).length > 0) return String(it.id);
          const ext = it.external_id != null && String(it.external_id).length > 0 ? String(it.external_id) : '';
          if (ext) return `ext:${ext}`;
          return `i:${it.created_at ?? ''}:${it.symbol}:${it.side}:${it.strategy}:${it.paper_or_live}:${index}`;
        }}
        contentContainerStyle={{ paddingBottom: scrollBottom, paddingTop: 4 }}
        refreshing={loading}
        onRefresh={load}
        renderItem={({ item }) => <TradeCard trade={item} />}
        ListEmptyComponent={
          loading ? (
            <ActivityIndicator color={colors.inverseBg} style={{ marginTop: 24 }} />
          ) : (
            <Text style={styles.empty}>
              No trades yet. On the Dashboard, tap Start auto-trading and keep the server running. Orders
              appear after a signal fires (usually during market hours).
            </Text>
          )
        }
      />
    </SafeAreaView>
  );
}
