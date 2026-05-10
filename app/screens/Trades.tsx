import { useFocusEffect } from '@react-navigation/native';
import React, { useCallback, useMemo, useState } from 'react';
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
import { TradeDetailModal } from '@/components/trading/TradeDetailModal';
import { getTrades } from '@/lib/api';
import { useRefreshOnAppActive, useStaleRequestGuard } from '@/lib/sync-hooks';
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
      marginTop: 6,
      marginBottom: 2,
      minHeight: 48,
      justifyContent: 'center',
      backgroundColor: c.bg,
      zIndex: 10,
      elevation: 8,
    },
    chipStripScroll: {
      width: '100%',
      minHeight: 44,
      maxHeight: 48,
    },
    chipStrip: {
      flexDirection: 'row',
      alignItems: 'center',
      flexWrap: 'nowrap',
      paddingVertical: 4,
      paddingRight: 2,
      minHeight: 44,
      gap: 4,
    },
    stripLabel: {
      flexShrink: 0,
      fontSize: 10,
      fontWeight: '700',
      color: c.textSecondary,
      marginRight: 2,
      textTransform: 'uppercase',
      letterSpacing: 0.4,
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
      minHeight: 30,
      minWidth: 32,
      paddingHorizontal: 8,
      paddingVertical: 4,
      justifyContent: 'center',
      borderRadius: TradingRadii.pill,
      borderWidth: 1.5,
      borderColor: 'transparent',
      backgroundColor: c.bg,
    },
    chipOn: {
      borderColor: c.inverseBg,
      backgroundColor: c.bg,
    },
    chipText: {
      fontSize: 12,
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
  const [detailTrade, setDetailTrade] = useState<TradeRow | null>(null);
  const staleGuard = useStaleRequestGuard();

  const load = useCallback(async () => {
    const isCurrent = staleGuard();
    setLoading(true);
    try {
      const data = await getTrades({
        strategy: strat === 'all' ? undefined : strat,
        paper_or_live: mode === 'all' ? undefined : mode,
        limit: 500,
      });
      if (!isCurrent()) return;
      setItems(Array.isArray(data) ? data : []);
    } catch {
      if (!isCurrent()) return;
      setItems([]);
    } finally {
      if (!isCurrent()) return;
      setLoading(false);
    }
  }, [strat, mode, staleGuard]);

  /**
   * Single load trigger: `useFocusEffect` fires on focus AND whenever `load`'s identity
   * changes (which happens when `strat` / `mode` filters change). This avoids the previous
   * double-load on mount where `useEffect(load)` and `useFocusRefresh(load)` both fired.
   */
  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );
  useRefreshOnAppActive(load);

  const handleTradePress = useCallback((t: TradeRow) => {
    setDetailTrade(t);
  }, []);

  const renderTrade = useCallback(
    ({ item }: { item: TradeRow }) => <TradeCard trade={item} onPress={handleTradePress} />,
    [handleTradePress],
  );

  const keyExtractor = useCallback((it: TradeRow, index: number) => {
    if (it.id != null && String(it.id).length > 0) return String(it.id);
    const ext = it.external_id != null && String(it.external_id).length > 0 ? String(it.external_id) : '';
    if (ext) return `ext:${ext}`;
    return `i:${it.created_at ?? ''}:${it.symbol}:${it.side}:${it.strategy}:${it.paper_or_live}:${index}`;
  }, []);

  const listEmpty = useMemo(
    () =>
      loading ? (
        <ActivityIndicator size="large" color={colors.inverseBg} style={{ marginTop: 24 }} />
      ) : (
        <Text style={styles.empty}>
          No trades yet. On the Dashboard, tap Start auto-trading and keep the server running. Orders
          appear after a signal fires (usually during market hours).
        </Text>
      ),
    [loading, colors.inverseBg, styles.empty],
  );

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
              hitSlop={{ top: 8, bottom: 8, left: 2, right: 2 }}
              onPress={() => setStrat(s)}
              accessibilityRole="button"
              accessibilityState={{ selected: strat === s }}
              accessibilityLabel={`Strategy filter, ${stratChipLabel(s)}`}>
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
              hitSlop={{ top: 8, bottom: 8, left: 2, right: 2 }}
              onPress={() => setMode(m)}
              accessibilityRole="button"
              accessibilityState={{ selected: mode === m }}
              accessibilityLabel={`Account mode filter, ${modeChipLabel(m)}`}>
              <Text style={[styles.chipText, mode === m && styles.chipTextOn]}>{modeChipLabel(m)}</Text>
            </TouchableOpacity>
          ))}
        </ScrollView>
      </View>

      <FlatList
        style={styles.list}
        accessibilityLabel="Trades list"
        showsVerticalScrollIndicator={false}
        showsHorizontalScrollIndicator={false}
        data={items}
        initialNumToRender={10}
        maxToRenderPerBatch={8}
        windowSize={7}
        updateCellsBatchingPeriod={50}
        removeClippedSubviews
        keyExtractor={keyExtractor}
        contentContainerStyle={{ paddingBottom: scrollBottom, paddingTop: 4 }}
        refreshing={loading}
        onRefresh={load}
        renderItem={renderTrade}
        ListEmptyComponent={listEmpty}
      />
      <TradeDetailModal
        trade={detailTrade}
        visible={detailTrade !== null}
        onClose={() => setDetailTrade(null)}
      />
    </SafeAreaView>
  );
}
