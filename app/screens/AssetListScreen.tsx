import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  FlatList,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  TouchableOpacity,
  View,
  type ListRenderItemInfo,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { BackToTopFab } from '@/components/trading/BackToTopFab';
import { formatApiError, getAiAssets, postPennyWatchlistScan, postSelectedAssets } from '@/lib/api';
import { useFocusRefresh, useRefreshOnAppActive, useStaleRequestGuard } from '@/lib/sync-hooks';
import { useTabScreenBottomPadding } from '@/lib/tab-safe-area';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { AiAssetRow, AiAssetSelection } from '@/lib/types';

function normSymbol(s: string): string {
  return String(s || '')
    .trim()
    .toUpperCase();
}

function computeNextWhitelist(
  sym: string,
  universe: string[],
  selected: string[],
  allow: boolean,
): string[] {
  const n = normSymbol;
  const isUnrestricted = selected.length === 0;
  if (allow) {
    if (isUnrestricted) return [];
    const set = new Set(selected.map(n));
    set.add(n(sym));
    const next = universe.filter((u) => set.has(n(u)));
    if (next.length >= universe.length) return [];
    return next;
  }
  if (isUnrestricted) {
    return universe.filter((u) => n(u) !== n(sym));
  }
  return selected.filter((s) => n(s) !== n(sym));
}

function patchAutoTrade(
  sym: string,
  enabled: boolean,
  prev: Record<string, boolean>,
): Record<string, boolean> {
  const k = normSymbol(sym);
  const next = { ...prev };
  if (enabled) {
    delete next[k];
  } else {
    next[k] = false;
  }
  return next;
}

function isWhitelisted(sym: string, universe: string[], selected: string[]): boolean {
  if (selected.length === 0) return true;
  const ns = normSymbol(sym);
  return selected.some((s) => normSymbol(s) === ns);
}

type AssetFilter = 'all' | 'stock' | 'crypto';
type SortMode = 'universe' | 'confidence' | 'symbol';

const FILTER_OPTS: AssetFilter[] = ['all', 'stock', 'crypto'];
const SORT_OPTS: SortMode[] = ['universe', 'confidence', 'symbol'];
/** Expanded tap area — pills are visually compact */
const CHIP_HIT_SLOP = { top: 10, bottom: 10, left: 8, right: 8 } as const;
const BACK_TOP_SCROLL_Y = 120;

function createAssetListStyles(c: TradingPalette) {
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
    input: {
      marginTop: 6,
      borderWidth: 1,
      borderColor: c.border,
      borderRadius: TradingRadii.input,
      paddingHorizontal: 12,
      paddingVertical: 8,
      fontSize: 15,
      color: c.text,
      backgroundColor: c.surface,
    },
    /**
     * Fixed-height slot so the asset list cannot overlap the type/sort row (flex overlap bug on some RN layouts).
     */
    chipToolbar: {
      marginTop: 0,
      marginBottom: 4,
      minHeight: 52,
      justifyContent: 'center',
      backgroundColor: c.bg,
      zIndex: 10,
      elevation: 8,
    },
    chipStripScroll: {
      width: '100%',
      minHeight: 48,
      maxHeight: 52,
    },
    chipStrip: {
      flexDirection: 'row',
      alignItems: 'center',
      flexWrap: 'nowrap',
      paddingVertical: 6,
      paddingRight: 4,
      minHeight: 48,
    },
    listWrap: { flex: 1 },
    loadBlock: {
      flex: 1,
      minHeight: 240,
      justifyContent: 'center',
      alignItems: 'center',
      paddingVertical: 32,
    },
    loadCaption: { marginTop: 14, fontSize: 15, color: c.muted, textAlign: 'center' },
    assetList: {
      flex: 1,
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
      minHeight: 16,
      backgroundColor: c.border,
      marginHorizontal: 4,
    },
    chip: {
      flexShrink: 0,
      alignSelf: 'center',
      minHeight: 32,
      minWidth: 36,
      justifyContent: 'center',
      paddingHorizontal: 10,
      paddingVertical: 4,
      borderRadius: TradingRadii.pill,
      /** Same border width always so selected state doesn’t resize and clip labels. */
      borderWidth: 2,
      borderColor: 'transparent',
      backgroundColor: c.bg,
      marginRight: 4,
    },
    /** Selected: black ring; same padding as base chip. */
    chipOn: {
      borderColor: c.inverseBg,
      backgroundColor: c.bg,
    },
    chipText: {
      fontSize: 13,
      fontWeight: '600',
      color: c.text,
      includeFontPadding: false,
    },
    chipTextOn: { fontWeight: '700' },
    err: { color: c.loss, marginTop: 4, fontSize: 14 },
    saving: { color: c.muted, marginTop: 2, fontSize: 13 },
    empty: { color: c.muted, marginTop: 20, fontSize: 15 },
    card: {
      borderWidth: 1,
      borderColor: c.border,
      borderRadius: TradingRadii.card,
      padding: 14,
      marginBottom: 8,
      backgroundColor: c.surface,
    },
    cardTop: {
      borderColor: c.text,
      backgroundColor: c.surface2,
    },
    cardHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start' },
    cardTitle: { flex: 1 },
    sym: { fontSize: 18, fontWeight: '700', color: c.text },
    topPill: {
      marginTop: 4,
      alignSelf: 'flex-start',
      fontSize: 11,
      fontWeight: '700',
      color: c.inverseText,
      backgroundColor: c.inverseBg,
      overflow: 'hidden',
      paddingHorizontal: 8,
      paddingVertical: 4,
      borderRadius: 6,
    },
    batchPill: {
      marginTop: 4,
      alignSelf: 'flex-start',
      fontSize: 11,
      fontWeight: '600',
      color: c.textSecondary,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      backgroundColor: c.surface2,
      paddingHorizontal: 8,
      paddingVertical: 4,
      borderRadius: 6,
    },
    pendingPill: {
      marginTop: 4,
      alignSelf: 'flex-start',
      fontSize: 11,
      fontWeight: '600',
      color: c.textSecondary,
      backgroundColor: c.borderHairline,
      paddingHorizontal: 8,
      paddingVertical: 4,
      borderRadius: 6,
    },
    meta: { marginTop: 4, fontSize: 12, color: c.muted },
    sig: { fontSize: 15, fontWeight: '800', letterSpacing: 0.3 },
    sigBuy: { color: c.profit },
    sigSell: { color: c.loss },
    sigHold: { color: c.muted },
    metrics: { flexDirection: 'row', flexWrap: 'wrap', gap: 12, marginTop: 10 },
    metric: { fontSize: 13, color: c.muted },
    metricStrong: { color: c.text, fontWeight: '700' },
    rowSwitch: {
      marginTop: 12,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      borderTopWidth: 1,
      borderTopColor: c.borderHairline,
      paddingTop: 12,
    },
    switchLabel: { flex: 1, paddingRight: 12 },
    switchText: { fontSize: 15, fontWeight: '600', color: c.text },
    switchSub: { fontSize: 12, color: c.muted, marginTop: 2 },
    pennyStrip: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 10,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      borderRadius: TradingRadii.card,
      paddingVertical: 8,
      paddingHorizontal: 12,
      marginBottom: 8,
      backgroundColor: c.surface2,
    },
    pennyStripTextCol: { flex: 1, minWidth: 0 },
    pennyStripLine: { fontSize: 12, fontWeight: '600', color: c.text, lineHeight: 16 },
    pennyStripHint: { fontSize: 11, color: c.muted, marginTop: 2, lineHeight: 14 },
    pennyStripWarn: { fontSize: 11, fontWeight: '600', color: c.warning, marginTop: 2 },
    pennyScanBtnCompact: {
      flexShrink: 0,
      backgroundColor: c.inverseBg,
      paddingVertical: 7,
      paddingHorizontal: 12,
      borderRadius: TradingRadii.pill,
      minWidth: 72,
      alignItems: 'center',
      justifyContent: 'center',
    },
    pennyScanBtnCompactText: { color: c.inverseText, fontSize: 13, fontWeight: '700' },
    pennyHelpHit: {
      flexShrink: 0,
      paddingVertical: 6,
      paddingHorizontal: 6,
      marginRight: -4,
    },
    pennyHelpChar: { fontSize: 14, fontWeight: '700', color: c.muted },
  });
}

type AssetListRowStyles = ReturnType<typeof createAssetListStyles>;

const AssetListRow = React.memo(function AssetListRow({
  item,
  wl,
  autoOn,
  onToggleWhitelist,
  onToggleAuto,
  switchTrack,
  thumbColor,
  styles,
}: {
  item: AiAssetRow;
  wl: boolean;
  autoOn: boolean;
  onToggleWhitelist: (sym: string, allow: boolean) => void;
  onToggleAuto: (sym: string, enabled: boolean) => void;
  switchTrack: { false: string; true: string };
  thumbColor: string;
  styles: AssetListRowStyles;
}) {
  const ready = item.scanner_ready !== false;
  const outsideBatch = ready === false && item.in_scan_batch === false;
  const awaitingBars = ready === false && item.in_scan_batch !== false;
  const top3 = ready && item.rank != null && item.rank <= 3;
  const u = (item.signal || '').toUpperCase();
  const sigStyle = u === 'BUY' ? styles.sigBuy : u === 'SELL' ? styles.sigSell : styles.sigHold;

  return (
    <View style={[styles.card, top3 && styles.cardTop]}>
      <View style={styles.cardHead}>
        <View style={styles.cardTitle}>
          <Text style={styles.sym}>{item.symbol}</Text>
          {top3 ? <Text style={styles.topPill}>AI #{item.rank}</Text> : null}
          {outsideBatch ? <Text style={styles.batchPill}>Outside AI batch</Text> : null}
          {awaitingBars ? <Text style={styles.pendingPill}>Awaiting data</Text> : null}
          <Text style={styles.meta}>
            {item.asset_type}
            {item.scanner_ready
              ? ` · regime ${item.regime ?? '—'}`
              : outsideBatch
                ? ' · outside scan batch cap'
                : ' · not enough bars yet'}
          </Text>
        </View>
        <Text style={[styles.sig, sigStyle]}>{item.signal}</Text>
      </View>
      <View style={styles.metrics}>
        <Text style={styles.metric}>
          Confidence{' '}
          <Text style={styles.metricStrong}>
            {item.confidence != null ? `${item.confidence}%` : '—'}
          </Text>
        </Text>
        <Text style={styles.metric}>
          Score{' '}
          <Text style={styles.metricStrong}>
            {item.score != null ? String(item.score) : '—'}
          </Text>
        </Text>
        <Text style={styles.metric}>Rank {item.rank != null ? item.rank : '—'}</Text>
        <Text style={styles.metric}>
          Profit{' '}
          <Text style={styles.metricStrong}>
            {item.signal === 'BUY' && item.ai_profit_rank != null ? `#${item.ai_profit_rank}` : '—'}
          </Text>
        </Text>
      </View>
      <View style={styles.rowSwitch}>
        <View style={styles.switchLabel}>
          <Text style={styles.switchText}>Allow AI to trade</Text>
          <Text style={styles.switchSub}>Unchecked removes symbol from the AI watchlist</Text>
        </View>
        <Switch
          value={wl}
          onValueChange={(v) => onToggleWhitelist(item.symbol, v)}
          trackColor={switchTrack}
          thumbColor={thumbColor}
        />
      </View>
      <View style={styles.rowSwitch}>
        <View style={styles.switchLabel}>
          <Text style={styles.switchText}>Auto-trade</Text>
          <Text style={styles.switchSub}>Allow buys for this symbol</Text>
        </View>
        <Switch
          value={wl && autoOn}
          onValueChange={(v) => onToggleAuto(item.symbol, v)}
          trackColor={switchTrack}
          thumbColor={thumbColor}
          disabled={!wl}
        />
      </View>
    </View>
  );
});

export default function AssetListScreen() {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createAssetListStyles(colors), [colors]);

  const scrollBottom = useTabScreenBottomPadding();

  const [rows, setRows] = useState<AiAssetRow[]>([]);
  const [universe, setUniverse] = useState<string[]>([]);
  const [topN, setTopN] = useState(3);
  const [scoredCount, setScoredCount] = useState<number | null>(null);
  const [selection, setSelection] = useState<AiAssetSelection>({
    selected_symbols: [],
    auto_trade_by_symbol: {},
    penny_stock_mode: false,
  });
  const [pennyWatchlistEmpty, setPennyWatchlistEmpty] = useState(false);
  const [pennyWatchlistCount, setPennyWatchlistCount] = useState(0);
  const [pennyScanning, setPennyScanning] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<AssetFilter>('all');
  const [sort, setSort] = useState<SortMode>('universe');

  const persistTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const listRef = useRef<FlatList<AiAssetRow>>(null);
  const [showBackTop, setShowBackTop] = useState(false);
  const showBackTopRef = useRef(false);
  const selectionRef = useRef(selection);
  selectionRef.current = selection;

  const onListScroll = useCallback((e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const next = e.nativeEvent.contentOffset.y > BACK_TOP_SCROLL_Y;
    if (next !== showBackTopRef.current) {
      showBackTopRef.current = next;
      setShowBackTop(next);
    }
  }, []);

  const staleGuard = useStaleRequestGuard();

  const load = useCallback(async () => {
    const isCurrent = staleGuard();
    setError(null);
    try {
      const data = await getAiAssets();
      if (!isCurrent()) return;
      setRows(data.assets);
      setUniverse(data.universe);
      setTopN(data.top_n);
      setScoredCount(
        data.scored_symbols_count != null ? data.scored_symbols_count : data.assets.length,
      );
      setSelection({
        selected_symbols: [...(data.selection?.selected_symbols ?? [])],
        auto_trade_by_symbol: { ...(data.selection?.auto_trade_by_symbol ?? {}) },
        penny_stock_mode: data.selection?.penny_stock_mode === true || data.penny_stock_mode === true,
      });
      setPennyWatchlistEmpty(data.penny_watchlist_empty === true);
      setPennyWatchlistCount(data.penny_watchlist_count ?? 0);
    } catch (e) {
      if (!isCurrent()) return;
      setError(formatApiError(e));
    } finally {
      if (!isCurrent()) return;
      setLoading(false);
      setRefreshing(false);
    }
  }, [staleGuard]);

  const pennyMode = selection.penny_stock_mode === true;

  useEffect(() => {
    if (pennyMode) {
      setFilter('stock');
    }
  }, [pennyMode]);

  useFocusRefresh(load);
  useRefreshOnAppActive(load);

  const schedulePersist = useCallback((nextSel: AiAssetSelection) => {
    if (persistTimer.current) clearTimeout(persistTimer.current);
    persistTimer.current = setTimeout(async () => {
      setSaving(true);
      setSaveError(null);
      try {
        const res = await postSelectedAssets({
          selected_symbols: nextSel.selected_symbols,
          auto_trade_by_symbol: nextSel.auto_trade_by_symbol,
        });
        if (res.ai_asset_selection) {
          setSelection({
            selected_symbols: [...(res.ai_asset_selection.selected_symbols ?? [])],
            auto_trade_by_symbol: { ...(res.ai_asset_selection.auto_trade_by_symbol ?? {}) },
            penny_stock_mode: res.ai_asset_selection.penny_stock_mode === true,
          });
        }
      } catch (e) {
        setSaveError(formatApiError(e));
      } finally {
        setSaving(false);
      }
    }, 480);
  }, []);

  const onToggleWhitelist = useCallback(
    (sym: string, allow: boolean) => {
      setSelection((prev) => {
        const nextSyms = computeNextWhitelist(sym, universe, prev.selected_symbols, allow);
        const next: AiAssetSelection = {
          selected_symbols: nextSyms,
          auto_trade_by_symbol: { ...prev.auto_trade_by_symbol },
          penny_stock_mode: prev.penny_stock_mode === true,
        };
        schedulePersist(next);
        return next;
      });
    },
    [universe, schedulePersist],
  );

  const onToggleAuto = useCallback(
    (sym: string, enabled: boolean) => {
      setSelection((prev) => {
        const auto = patchAutoTrade(sym, enabled, prev.auto_trade_by_symbol);
        const next: AiAssetSelection = {
          selected_symbols: [...prev.selected_symbols],
          auto_trade_by_symbol: auto,
          penny_stock_mode: prev.penny_stock_mode === true,
        };
        schedulePersist(next);
        return next;
      });
    },
    [schedulePersist],
  );

  const indexBySymbol = useMemo(() => {
    const m = new Map<string, number>();
    universe.forEach((s, i) => m.set(normSymbol(s), i));
    return m;
  }, [universe]);

  const filteredSorted = useMemo(() => {
    const q = query.trim().toLowerCase();
    let list = rows.filter((r) => {
      if (filter === 'stock' && r.asset_type !== 'stock') return false;
      if (filter === 'crypto' && r.asset_type !== 'crypto') return false;
      if (q && !r.symbol.toLowerCase().includes(q)) return false;
      return true;
    });
    if (sort === 'symbol') {
      list = [...list].sort((a, b) => a.symbol.localeCompare(b.symbol));
    } else if (sort === 'universe') {
      list = [...list].sort((a, b) => {
        const ia = indexBySymbol.get(normSymbol(a.symbol)) ?? 9999;
        const ib = indexBySymbol.get(normSymbol(b.symbol)) ?? 9999;
        return ia - ib;
      });
    } else {
      list = [...list].sort((a, b) => {
        const na = a.confidence == null ? -Infinity : a.confidence;
        const nb = b.confidence == null ? -Infinity : b.confidence;
        if (nb !== na) return nb - na;
        const ra = a.rank ?? 9999;
        const rb = b.rank ?? 9999;
        return ra - rb;
      });
    }
    return list;
  }, [rows, query, filter, sort, indexBySymbol]);


  const switchTrack = useMemo(
    () => ({ false: colors.border, true: colors.inverseBg }),
    [colors.border, colors.inverseBg],
  );

  const keyExtractor = useCallback((it: AiAssetRow) => it.symbol, []);

  const renderItem = useCallback(
    ({ item }: ListRenderItemInfo<AiAssetRow>) => {
      const sel = selectionRef.current;
      const wl = isWhitelisted(item.symbol, universe, sel.selected_symbols);
      const autoOn = sel.auto_trade_by_symbol[normSymbol(item.symbol)] !== false;
      return (
        <AssetListRow
          item={item}
          wl={wl}
          autoOn={autoOn}
          onToggleWhitelist={onToggleWhitelist}
          onToggleAuto={onToggleAuto}
          switchTrack={switchTrack}
          thumbColor={colors.bg}
          styles={styles}
        />
      );
    },
    [universe, onToggleWhitelist, onToggleAuto, switchTrack, colors.bg, styles],
  );

  const runPennyUniverseScan = useCallback(async () => {
    setPennyScanning(true);
    setError(null);
    try {
      await postPennyWatchlistScan();
      await load();
      Alert.alert('Penny scan complete', 'Watchlist refreshed. AI scores updated for the penny universe.');
    } catch (e) {
      Alert.alert('Penny scan failed', formatApiError(e));
    } finally {
      setPennyScanning(false);
    }
  }, [load]);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <Text style={styles.title}>{pennyMode ? 'Assets · Penny' : 'Assets'}</Text>
      <Text style={styles.sub} numberOfLines={pennyMode ? 2 : 3}>
        {pennyMode
          ? `${universe.length} symbols · ${pennyWatchlistCount} on server list · ${scoredCount ?? 0} scanned · top ${topN} auto · Settings to turn off`
          : `${universe.length} Alpaca tradable${
              scoredCount != null ? ` · ${scoredCount} in AI scan batch` : ''
            } · BUYs ordered by AI profit score · top ${topN} for auto-entry`}
      </Text>

      {pennyMode ? (
          <View style={styles.pennyStrip}>
            <View style={styles.pennyStripTextCol}>
              <Text style={styles.pennyStripLine} numberOfLines={1}>
                Server penny scan · $0.30–$5 NYSE/NASDAQ
              </Text>
              {pennyWatchlistEmpty ? (
                <Text style={styles.pennyStripWarn} numberOfLines={2}>
                  Watchlist empty — auto-trades blocked until you Scan.
                </Text>
              ) : (
                <Text style={styles.pennyStripHint} numberOfLines={1}>
                  Tap Scan to rebuild the list (runs a few minutes on the server).
                </Text>
              )}
            </View>
            <TouchableOpacity
              onPress={() =>
                Alert.alert(
                  'Penny mode',
                  'Only symbols from the latest server penny scan appear here. Scan runs that job on the server (Alpaca). Turn off penny mode in Settings to use the full asset list.',
                )
              }
              style={styles.pennyHelpHit}
              hitSlop={{ top: 8, bottom: 8, left: 12, right: 12 }}
              accessibilityRole="button"
              accessibilityLabel="Penny mode help">
              <Text style={styles.pennyHelpChar}>ⓘ</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={styles.pennyScanBtnCompact}
              activeOpacity={0.85}
              disabled={pennyScanning}
              onPress={() => void runPennyUniverseScan()}
              accessibilityRole="button"
              accessibilityLabel="Scan penny stocks on server">
              {pennyScanning ? (
                <ActivityIndicator color={colors.inverseText} size="small" />
              ) : (
                <Text style={styles.pennyScanBtnCompactText}>Scan</Text>
              )}
            </TouchableOpacity>
          </View>
      ) : null}

      <TextInput
        placeholder="Search"
        placeholderTextColor={colors.mutedLight}
        value={query}
        onChangeText={setQuery}
        autoCapitalize="none"
        autoCorrect={false}
        style={styles.input}
      />

      <View style={styles.chipToolbar}>
        <ScrollView
          horizontal
          style={styles.chipStripScroll}
          showsHorizontalScrollIndicator={false}
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
          removeClippedSubviews={false}
          contentContainerStyle={styles.chipStrip}>
          <Text style={styles.stripLabel}>Type</Text>
          {FILTER_OPTS.map((f) => (
            <TouchableOpacity
              key={f}
              activeOpacity={0.85}
              hitSlop={CHIP_HIT_SLOP}
              style={[styles.chip, filter === f && styles.chipOn]}
              onPress={() => setFilter(f)}
              accessibilityRole="button"
              accessibilityState={{ selected: filter === f }}
              accessibilityLabel={`Filter assets by type, ${f === 'all' ? 'all' : f === 'stock' ? 'stocks' : 'crypto'}`}>
              <Text style={[styles.chipText, filter === f && styles.chipTextOn]}>
                {f === 'all' ? 'All' : f === 'stock' ? 'Stock' : 'Crypto'}
              </Text>
            </TouchableOpacity>
          ))}
          <View style={styles.stripDivider} />
          <Text style={styles.stripLabel}>Sort</Text>
          {SORT_OPTS.map((s) => (
            <TouchableOpacity
              key={s}
              activeOpacity={0.85}
              hitSlop={CHIP_HIT_SLOP}
              style={[styles.chip, sort === s && styles.chipOn]}
              onPress={() => setSort(s)}
              accessibilityRole="button"
              accessibilityState={{ selected: sort === s }}
              accessibilityLabel={`Sort by ${s === 'universe' ? 'list order' : s === 'confidence' ? 'AI confidence' : 'alphabetical'}`}>
              <Text style={[styles.chipText, sort === s && styles.chipTextOn]}>
                {s === 'universe' ? 'List' : s === 'confidence' ? 'Conf' : 'A–Z'}
              </Text>
            </TouchableOpacity>
          ))}
        </ScrollView>
      </View>

      {error ? <Text style={styles.err}>{error}</Text> : null}
      {saveError ? <Text style={styles.err}>{saveError}</Text> : null}
      {saving ? <Text style={styles.saving}>Saving…</Text> : null}

      {loading ? (
        <View style={styles.loadBlock}>
          <ActivityIndicator size="large" color={colors.inverseBg} accessibilityLabel="Loading assets" />
          <Text style={styles.loadCaption}>Loading assets…</Text>
        </View>
      ) : (
        <View style={styles.listWrap}>
          <FlatList
            ref={listRef}
            style={styles.assetList}
            accessibilityLabel="AI asset list"
            showsVerticalScrollIndicator={false}
            showsHorizontalScrollIndicator={false}
            data={filteredSorted}
            extraData={selection}
            keyExtractor={keyExtractor}
            renderItem={renderItem}
            initialNumToRender={10}
            maxToRenderPerBatch={6}
            windowSize={7}
            updateCellsBatchingPeriod={50}
            removeClippedSubviews
            refreshControl={
              <RefreshControl
                refreshing={refreshing}
                onRefresh={() => {
                  setRefreshing(true);
                  load();
                }}
                tintColor={colors.inverseBg}
              />
            }
            contentContainerStyle={{ paddingBottom: scrollBottom, paddingTop: 0 }}
            scrollEventThrottle={16}
            onScroll={onListScroll}
            ListEmptyComponent={
              <Text style={styles.empty}>No assets match filters.</Text>
            }
          />
          <BackToTopFab
            visible={showBackTop && filteredSorted.length > 0}
            bottom={scrollBottom}
            onPress={() => {
              listRef.current?.scrollToOffset({ offset: 0, animated: true });
              showBackTopRef.current = false;
              setShowBackTop(false);
            }}
          />
        </View>
      )}
    </SafeAreaView>
  );
}
