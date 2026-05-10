import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { useFocusEffect } from '@react-navigation/native';
import * as Haptics from 'expo-haptics';
import { useRouter } from 'expo-router';
import React, { useCallback, useMemo, useRef, useState } from 'react';
import {
    ActivityIndicator,
    Alert,
    AppState,
    RefreshControl,
    ScrollView,
    StyleSheet,
    Switch,
    Text,
    TouchableOpacity,
    useWindowDimensions,
    View,
    type AppStateStatus,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { ApiErrorPanel } from '@/components/api/ApiErrorPanel';
import { ApiLoadingLayout } from '@/components/api/ApiLoadingLayout';
import { DashboardAiChat } from '@/components/trading/DashboardAiChat';
import { LiveActivityFeed } from '@/components/trading/LiveActivityFeed';
import { PnlAttributionDonut } from '@/components/trading/PnlAttributionDonut';
import { PortfolioChart } from '@/components/trading/PortfolioChart';
import { StockMarquee } from '@/components/trading/StockMarquee';
import {
    formatApiError,
    getAccount,
    getApiBaseUrl,
    getPerformance,
    getPerformanceAnalytics,
    getPerformanceByExitReason,
    getPerformanceInsights,
    getPortfolioHistory,
    getPositions,
    getSettings,
    getSlippageSummary,
    getTraderActivity,
    getTraderStatus,
    patchSettings,
    postManualTrade,
    postScannerExit,
    setAutoTrade,
} from '@/lib/api';
import { formatAppDateFromApiHint, formatAppTime } from '@/lib/appDateTime';
import { buildEdgeWinnerSettingsPatch } from '@/lib/strategyEdgeDrive';
import { buildBestStrategyInsight } from '@/lib/strategyProfitPick';
import { useStaleRequestGuard } from '@/lib/sync-hooks';
import { useTabScreenBottomPadding } from '@/lib/tab-safe-area';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, TradingSpacing, type TradingPalette } from '@/lib/trading-theme';
import type {
    AccountInfo,
    AppSettingsResponse,
    ExitReasonAttributionResponse,
    PerformanceAnalyticsWindowMeta,
    PerformanceInsightsResponse,
    PerformanceRow,
    PortfolioHistoryResponse,
    PositionRow,
    SlippageSummaryResponse,
    StrategyAnalyticsRow,
    TraderActivityResponse,
    TraderStatusSnapshot,
} from '@/lib/types';
import { getUsEquityMarketSummary } from '@/lib/usMarketHours';

const ANALYTICS_PRESETS = ['all', '30d', '90d'] as const;
type AnalyticsPreset = (typeof ANALYTICS_PRESETS)[number];

const CHART_PERIODS = ['1D', '1W', '1M', '1A'] as const;

/** Chip label shown before P/L (matches period row; annual → 1Y). */
const CHART_PNL_LABEL: Record<(typeof CHART_PERIODS)[number], string> = {
  '1D': '1D',
  '1W': '1W',
  '1M': '1M',
  '1A': '1Y',
};

/** Scroll horizontal padding (20+20) + card inner padding (18+18). */
const chartInnerWidth = (windowW: number) =>
  Math.max(260, windowW - 40 - 36);

function fmtMoney(v: string | number | undefined): string {
  if (v === undefined) return '—';
  const n = typeof v === 'string' ? parseFloat(v) : v;
  if (!Number.isFinite(n)) return String(v);
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatSignedChange(change: number, pct: number, showPct: boolean = true): string {
  const money = Math.abs(change).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const sign = change >= 0 ? '+' : '−';
  if (!showPct) {
    return `${sign}$${money}`;
  }
  const pabs = Math.abs(pct).toFixed(2);
  const ps = pct >= 0 ? '+' : '−';
  return `${sign}$${money} (${ps}${pabs}%)`;
}

function equityDeltaVsFirstPoint(
  ph: PortfolioHistoryResponse | undefined,
  currentEquity: number,
): { change: number; pct: number; baseline: number; showPct: boolean } | null {
  if (!ph || ph.status !== 'ok' || ph.equity.length === 0 || !Number.isFinite(currentEquity)) return null;
  const baseline = ph.equity[0];
  if (!Number.isFinite(baseline)) return null;
  if (Math.abs(baseline) < 1e-9) {
    return { change: currentEquity, pct: 0, baseline: 0, showPct: false };
  }
  const change = currentEquity - baseline;
  const pct = (change / baseline) * 100;
  return { change, pct, baseline, showPct: true };
}

export default function DashboardScreen() {
  const router = useRouter();
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createDashboardStyles(colors), [colors]);
  const autoSwitchTrack = useMemo(
    () => ({ false: colors.border, true: colors.inverseBg }) as const,
    [colors],
  );

  const [account, setAccount] = useState<AccountInfo | null>(null);
  const [positions, setPositions] = useState<PositionRow[]>([]);
  const [perf, setPerf] = useState<PerformanceRow[]>([]);
  const [settings, setSettings] = useState<AppSettingsResponse | null>(null);
  const [trader, setTrader] = useState<TraderStatusSnapshot | null>(null);
  const [activity, setActivity] = useState<TraderActivityResponse | null>(null);
  const [perfAnalytics, setPerfAnalytics] = useState<StrategyAnalyticsRow[] | null>(null);
  const [exitAttribution, setExitAttribution] =
    useState<ExitReasonAttributionResponse | null>(null);
  const [slippage, setSlippage] = useState<SlippageSummaryResponse | null>(null);
  const [analyticsMeta, setAnalyticsMeta] = useState<{
    broker_mode: string;
    date: string;
    window?: PerformanceAnalyticsWindowMeta | null;
  } | null>(null);
  const [analyticsPreset, setAnalyticsPreset] = useState<AnalyticsPreset>('all');
  const [insights, setInsights] = useState<PerformanceInsightsResponse | null>(null);
  const [lastRefresh, setLastRefresh] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [autoBusy, setAutoBusy] = useState(false);
  const [edgeApplyBusy, setEdgeApplyBusy] = useState(false);
  const [sellBusySym, setSellBusySym] = useState<string | null>(null);
  const [scannerExitBusy, setScannerExitBusy] = useState(false);
  const [autoSellScannerBusy, setAutoSellScannerBusy] = useState(false);
  const [advancedAnalyticsOpen, setAdvancedAnalyticsOpen] = useState(false);
  const [chartPeriod, setChartPeriod] = useState<(typeof CHART_PERIODS)[number]>('1D');
  const [portfolio, setPortfolio] = useState<PortfolioHistoryResponse | undefined>(undefined);
  /** Alpaca 1Y (1A) series for “vs start of year chart” when a shorter range is selected. */
  const [portfolioYear, setPortfolioYear] = useState<PortfolioHistoryResponse | undefined>(undefined);
  const { width: windowWidth } = useWindowDimensions();
  const chartWidth = chartInnerWidth(windowWidth);
  /** Space above the native tab bar + home indicator so the last cards aren’t clipped. */
  const scrollBottomPadding = useTabScreenBottomPadding();
  const staleGuard = useStaleRequestGuard();

  const load = useCallback(async () => {
    const isCurrent = staleGuard();
    setError(null);
    try {
      const emptyPh = {
        status: 'error' as const,
        detail: 'Could not load portfolio history',
        timestamps: [] as string[],
        equity: [] as number[],
      };
      const histPromises: [
        Promise<PortfolioHistoryResponse>,
        Promise<PortfolioHistoryResponse | null>,
      ] =
        chartPeriod === '1A'
          ? [
              getPortfolioHistory({ period: chartPeriod }).catch(() => ({ ...emptyPh })),
              Promise.resolve(null),
            ]
          : [
              getPortfolioHistory({ period: chartPeriod }).catch(() => ({ ...emptyPh })),
              getPortfolioHistory({ period: '1A' }).catch(() => null),
            ];

      /**
       * Default view ('all') only needs the most recent slice of the per-strategy table to
       * render the cards. The bigger payload is reserved for the explicit 30d / 90d windows
       * where the day filter on the server keeps the response bounded anyway.
       */
      const analyticsParams =
        analyticsPreset === 'all'
          ? { limit: 120 }
          : { limit: 240, days: analyticsPreset === '30d' ? 30 : 90 };

      const exitAttrParams =
        analyticsPreset === 'all'
          ? { limit: 600 }
          : { limit: 600, days: analyticsPreset === '30d' ? 30 : 90 };

      const [a, p, s, ph, phYear, posRows, act, pa, traderSnap, ear, slip, pi] = await Promise.all([
        getAccount(),
        getPerformance(),
        getSettings(),
        histPromises[0],
        histPromises[1],
        getPositions().catch(() => [] as PositionRow[]),
        getTraderActivity().catch(() => ({ poll_interval_sec: 30, events: [] })),
        getPerformanceAnalytics(analyticsParams).catch(() => null),
        getTraderStatus().catch(() => null as TraderStatusSnapshot | null),
        getPerformanceByExitReason(exitAttrParams).catch(
          () => null as ExitReasonAttributionResponse | null,
        ),
        getSlippageSummary({ days: 7 }).catch(
          () => null as SlippageSummaryResponse | null,
        ),
        getPerformanceInsights({ days: 14, slippage_days: 7 }).catch(
          () => null as PerformanceInsightsResponse | null,
        ),
      ]);
      if (!isCurrent()) return;
      setAccount(a);
      setSettings(s);
      setPositions(Array.isArray(posRows) ? posRows : []);
      setPerf(Array.isArray(p) ? p : [p]);
      setPortfolio(ph);
      setPortfolioYear(chartPeriod === '1A' ? ph : phYear ?? undefined);
      setActivity(act);
      setTrader(traderSnap);
      if (pa && Array.isArray(pa.strategies)) {
        setPerfAnalytics(pa.strategies);
        setAnalyticsMeta({
          broker_mode: String(pa.broker_mode),
          date: pa.date,
          window: pa.window ?? null,
        });
      } else {
        setPerfAnalytics(null);
        setAnalyticsMeta(null);
      }
      setExitAttribution(ear);
      setSlippage(slip);
      setInsights(pi);
    } catch (e) {
      if (!isCurrent()) return;
      setError(e instanceof Error ? e.message : 'Failed to load');
    } finally {
      if (!isCurrent()) return;
      setLastRefresh(formatAppTime(new Date(), { withSeconds: true }));
      setLoading(false);
      setRefreshing(false);
    }
  }, [chartPeriod, analyticsPreset, staleGuard]);

  /**
   * Heavy dashboard batch (Promise.all of ~9 GETs) — only re-poll while the app is foregrounded
   * and this tab is focused. The background rate is intentionally slower than the previous 5s:
   * the cache layer in lib/api.ts serves cross-screen reads so the visible numbers still feel
   * live without hammering the API every few seconds.
   */
  const appStateRef = useRef<AppStateStatus>(AppState.currentState);
  useFocusEffect(
    useCallback(() => {
      void load();
      const id = setInterval(() => {
        if (appStateRef.current === 'active') void load();
      }, 15_000);
      const sub = AppState.addEventListener('change', (s) => {
        const wasInactive = appStateRef.current !== 'active';
        appStateRef.current = s;
        if (s === 'active' && wasInactive) void load();
      });
      return () => {
        clearInterval(id);
        sub.remove();
      };
    }, [load]),
  );

  const usMarket = getUsEquityMarketSummary(new Date());

  const onRefresh = () => {
    setRefreshing(true);
    load();
  };

  const currentEquity = useMemo(() => {
    if (!account || account.status === 'disconnected' || account.status === 'error') return null;
    const cur = parseFloat(account.equity);
    return Number.isFinite(cur) ? cur : null;
  }, [account]);

  /**
   * Portfolio history bars from Alpaca can lag behind GET /account equity; the chart "Last equity"
   * would otherwise disagree with the Account card. Snap the terminal point to live equity.
   */
  const chartSeries = useMemo(() => {
    if (!portfolio || portfolio.status !== 'ok' || portfolio.equity.length === 0) {
      return { equity: [] as number[], timestamps: [] as string[] };
    }
    const equity = [...portfolio.equity];
    const ts = portfolio.timestamps;
    if (currentEquity != null && Number.isFinite(currentEquity)) {
      equity[equity.length - 1] = currentEquity;
    }
    if (
      currentEquity != null &&
      Number.isFinite(currentEquity) &&
      ts.length === equity.length &&
      ts.length > 0
    ) {
      return {
        equity,
        timestamps: [...ts.slice(0, -1), new Date().toISOString()],
      };
    }
    return { equity, timestamps: [...ts] };
  }, [portfolio, currentEquity]);

  /** P/L vs first point of the chart range (same horizon as 1D / 1W / 1M / 1Y chip). */
  const periodChange = useMemo(
    () => (currentEquity != null ? equityDeltaVsFirstPoint(portfolio, currentEquity) : null),
    [portfolio, currentEquity],
  );

  /** vs first point of Alpaca 1Y portfolio history (when chart range is shorter than 1Y). */
  const yearChange = useMemo(
    () =>
      chartPeriod !== '1A' && currentEquity != null
        ? equityDeltaVsFirstPoint(portfolioYear, currentEquity)
        : null,
    [chartPeriod, portfolioYear, currentEquity],
  );

  /** API uses paper until live gates pass, even if Settings says Live — must match Alpaca’s same tab (Paper vs Live). */
  const brokerDataLabel = (account?.paper_or_live ?? portfolio?.paper_or_live ?? settings?.paper_or_live ?? '')
    .toString()
    .toUpperCase();
  const settingsModeLabel = (settings?.paper_or_live ?? '').toString().toUpperCase();

  const perfByKey = useMemo(() => {
    const m: Record<string, PerformanceRow> = {};
    for (const r of perf) m[r.strategy] = r;
    return m;
  }, [perf]);

  const strategyInsight = useMemo(
    () =>
      buildBestStrategyInsight({
        analytics: perfAnalytics,
        legacyPerf: perf,
        analyticsPreset,
      }),
    [perfAnalytics, perf, analyticsPreset],
  );

  const applyEdgeWinnerToAutoTrade = useCallback(() => {
    if (strategyInsight.mode === 'empty') return;
    const patch = buildEdgeWinnerSettingsPatch(strategyInsight.strategy);
    if (!patch) {
      Alert.alert(
        'Strategy edge',
        `“${strategyInsight.strategy}” is not mapped to auto-trading toggles yet. Enable it manually under Settings or the strategy panel.`,
      );
      return;
    }
    Alert.alert(
      'Enable auto-trading with this strategy only?',
      `Fiboflow will turn on auto-trading and enable only “${strategyInsight.strategy}”, disabling other classic toggles and routing so the server loop follows this pick. Past PnL does not guarantee future results.`,
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Apply',
          onPress: () => {
            setEdgeApplyBusy(true);
            void (async () => {
              try {
                const next = await patchSettings(patch);
                setSettings(next);
                await load();
                void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
              } catch (e) {
                Alert.alert('Could not apply', formatApiError(e));
              } finally {
                setEdgeApplyBusy(false);
              }
            })();
          },
        },
      ],
    );
  }, [strategyInsight, load]);

  /**
   * Why this exists: win-rate is computed only from trades whose `pnl` field
   * is non-null, and `pnl` is written on the SELL/close side. Until at least
   * one position has actually been closed, every per-strategy card shows
   * "Win 0%" — which looks like a bug but is really "no closes yet".
   * This summary makes that obvious before the user starts hunting for one.
   */
  const openPositionsCount = useMemo(
    () =>
      positions.reduce((acc, row) => {
        const q = parseFloat(row.qty);
        return Number.isFinite(q) && Math.abs(q) > 1e-9 ? acc + 1 : acc;
      }, 0),
    [positions],
  );
  const closedTradesCount = useMemo(() => {
    if (perfAnalytics && perfAnalytics.length > 0) {
      return perfAnalytics.reduce(
        (acc, row) => acc + (row.trades_with_pnl ?? 0),
        0,
      );
    }
    return perf.reduce((acc, row) => acc + (row.trades_count ?? 0), 0);
  }, [perfAnalytics, perf]);

  /** Open long positions for manual sells + unrealized P/L from Alpaca. */
  const openPositionRows = useMemo(() => {
    const rows = positions
      .map((row) => {
        const q = parseFloat(row.qty);
        if (!Number.isFinite(q) || Math.abs(q) < 1e-9) return null;
        const sym = (row.symbol ?? '').trim();
        if (!sym) return null;
        const upl = parseFloat(row.unrealized_pl);
        return {
          sym,
          q: Math.abs(q),
          unrealizedPl: Number.isFinite(upl) ? upl : null as number | null,
        };
      })
      .filter((x): x is NonNullable<typeof x> => x != null)
      .sort((a, b) => a.sym.localeCompare(b.sym));
    return rows;
  }, [positions]);

  const requestSellPosition = useCallback(
    (sym: string, qty: number) => {
      const modeLabel = account?.paper_or_live ? String(account.paper_or_live).toUpperCase() : '';
      Alert.alert(
        `Sell ${sym}?`,
        `Submit close for ${qty} shares (${modeLabel || 'broker'} mode).`,
        [
          { text: 'Cancel', style: 'cancel' },
          {
            text: 'Sell',
            style: 'destructive',
            onPress: () => {
              setSellBusySym(sym);
              void (async () => {
                try {
                  await postManualTrade({ symbol: sym, side: 'SELL', qty });
                  await load();
                  void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
                } catch (e) {
                  Alert.alert('Sell failed', formatApiError(e));
                } finally {
                  setSellBusySym(null);
                }
              })();
            },
          },
        ],
      );
    },
    [account?.paper_or_live, load],
  );

  const onToggleAutoSellScanner = useCallback(
    (enabled: boolean) => {
      setAutoSellScannerBusy(true);
      void (async () => {
        try {
          const next = await patchSettings({ auto_sell_scanner_signal: enabled });
          setSettings(next);
        } catch (e) {
          Alert.alert('Could not update setting', formatApiError(e));
        } finally {
          setAutoSellScannerBusy(false);
        }
      })();
    },
    [],
  );

  const requestScannerExitNow = useCallback(() => {
    Alert.alert(
      'Run scanner exits?',
      'Closes positions where the current AI scanner ranks the symbol as SELL (same logic as auto-close).',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Run',
          onPress: () => {
            setScannerExitBusy(true);
            void (async () => {
              try {
                const res = await postScannerExit();
                await load();
                const parts = [
                  res.failed?.length ? `Failed: ${res.failed.join('; ')}` : null,
                  res.closed?.length ? `Closed: ${res.closed.join(', ')}` : null,
                  res.skipped?.length ? `Skipped (${res.skipped.length})` : null,
                ].filter(Boolean);
                if (res.failed?.length) {
                  void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
                } else {
                  void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
                }
                Alert.alert('Scanner exit', parts.join('\n') || 'No actions.');
              } catch (e) {
                Alert.alert('Scanner exit failed', formatApiError(e));
              } finally {
                setScannerExitBusy(false);
              }
            })();
          },
        },
      ],
    );
  }, [load]);

  function Row({ label, value }: { label: string; value: string }) {
    return (
      <View style={styles.row}>
        <Text style={styles.label}>{label}</Text>
        <Text style={styles.value}>{value}</Text>
      </View>
    );
  }

  function RowMultiline({ label, value }: { label: string; value: string }) {
    return (
      <View style={styles.rowMultiline}>
        <Text style={styles.label}>{label}</Text>
        <Text style={styles.valueMultiline} selectable>
          {value}
        </Text>
      </View>
    );
  }

  if (loading && !account) {
    return <ApiLoadingLayout message="Connecting…" showApiUrl edges={['top']} />;
  }

  if (!account && error) {
    return (
      <ApiErrorPanel
        userMessage="We couldn’t load the dashboard. Check your network and that the server is running."
        technicalDetail={error}
        onRetry={() => {
          setLoading(true);
          void load();
        }}
        apiBaseUrl={getApiBaseUrl()}
        showPhysicalDeviceHelp
        edges={['top']}
      />
    );
  }

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <StockMarquee />
      <ScrollView
        nestedScrollEnabled
        showsVerticalScrollIndicator={false}
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={[styles.content, { paddingBottom: scrollBottomPadding }]}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.inverseBg} />
        }
      >
        <View style={styles.titleRow}>
          <View style={styles.titleBlock}>
            <Text style={styles.title}>Fiboflow</Text>
            <View style={styles.subtitleRow}>
              <Text style={styles.subtitle}>Trading</Text>
              {account?.paper_or_live != null && String(account.paper_or_live) !== '' ? (
                <View
                  style={[
                    styles.envPill,
                    String(account.paper_or_live) === 'live' ? styles.envPillLive : styles.envPillPaper,
                  ]}
                  accessibilityLabel={
                    String(account.paper_or_live) === 'live' ? 'Live account' : 'Paper account'
                  }>
                  <Text style={styles.envPillText}>
                    {String(account.paper_or_live) === 'live' ? 'LIVE' : 'PAPER'}
                  </Text>
                </View>
              ) : null}
            </View>
            {lastRefresh ? <Text style={styles.dataFresh}>Updated {lastRefresh}</Text> : null}
          </View>
          <View style={styles.headerActions}>
            <TouchableOpacity
              style={styles.guideBtn}
              onPress={() => router.push('/learn')}
              activeOpacity={0.85}
              accessibilityRole="button"
              accessibilityLabel="Open trading guide">
              <Text style={styles.guideBtnText}>Guide</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={styles.profileOrb}
              onPress={() => router.push('/profile')}
              activeOpacity={0.85}
              accessibilityRole="button"
              accessibilityLabel="Open profile and stats">
              <Text style={styles.profileOrbText}>P</Text>
            </TouchableOpacity>
          </View>
        </View>
        {error ? <Text style={styles.err}>{error}</Text> : null}

        <View
          style={[
            styles.marketHoursBar,
            usMarket.isOpen ? styles.marketHoursBarOpen : styles.marketHoursBarClosed,
          ]}
          accessibilityRole="summary"
          accessibilityLabel={`${usMarket.headline}. ${usMarket.detailLine}`}>
          <View
            style={[styles.marketHoursDot, usMarket.isOpen ? styles.marketHoursDotOpen : styles.marketHoursDotClosed]}
          />
          <View style={styles.marketHoursTextCol}>
            <Text style={styles.marketHoursHeadline}>{usMarket.headline}</Text>
            <Text style={styles.marketHoursDetail}>{usMarket.detailLine}</Text>
          </View>
        </View>

        {account?.status === 'disconnected' || account?.status === 'error' ? (
          <View style={styles.banner}>
            <Text style={styles.bannerTitle}>Alpaca not connected</Text>
            <Text style={styles.bannerBody}>
              {account.detail ??
                'Add your paper API keys to server/.env (ALPACA_PAPER_KEY and ALPACA_PAPER_SECRET from the Alpaca paper dashboard), restart uvicorn, then pull to refresh.'}
            </Text>
          </View>
        ) : null}

        <View style={styles.autoToggleBar}>
          <Text style={styles.autoToggleLabel}>Auto-trading</Text>
          <View style={styles.autoToggleRight}>
            <Text style={styles.autoToggleState}>{settings?.auto_trade ? 'On' : 'Off'}</Text>
            <Switch
              value={!!settings?.auto_trade}
              disabled={autoBusy}
              onValueChange={async (v) => {
                setAutoBusy(true);
                try {
                  const next = await setAutoTrade({ enabled: v });
                  setSettings(next);
                  await load();
                  if (v) {
                    void Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
                  }
                } catch (e) {
                  Alert.alert('Auto-trading', formatApiError(e));
                } finally {
                  setAutoBusy(false);
                }
              }}
              trackColor={autoSwitchTrack}
              thumbColor={colors.bg}
              ios_backgroundColor={colors.border}
              accessibilityLabel="Auto trading"
              accessibilityHint="When on, the server can place trades according to your settings"
            />
          </View>
        </View>

        <View style={styles.card}>
          <Text style={styles.cardTitle}>Portfolio</Text>
          {periodChange ? (
            <Text
              style={[
                styles.dailyChange,
                { color: periodChange.change >= 0 ? colors.profit : colors.loss },
              ]}>
              {CHART_PNL_LABEL[chartPeriod]}{' '}
              {formatSignedChange(periodChange.change, periodChange.pct, periodChange.showPct)}
            </Text>
          ) : portfolio?.status === 'error' && account?.status !== 'disconnected' && account?.status !== 'error' ? (
            <Text style={styles.dailyMuted}>
              {CHART_PNL_LABEL[chartPeriod]} —
            </Text>
          ) : null}
          {periodChange && currentEquity != null ? (
            <View style={styles.portfolioBreakdown}>
              <Row
                label={`Alpaca at start (${CHART_PNL_LABEL[chartPeriod]})`}
                value={`$${fmtMoney(periodChange.baseline)}`}
              />
              <Row label="Current equity" value={`$${fmtMoney(currentEquity)}`} />
              <View style={styles.row}>
                <Text style={styles.label}>Difference</Text>
                <Text
                  style={[
                    styles.value,
                    { color: periodChange.change >= 0 ? colors.profit : colors.loss },
                  ]}>
                  {formatSignedChange(periodChange.change, periodChange.pct, periodChange.showPct)}
                </Text>
              </View>
            </View>
          ) : null}
          {yearChange ? (
            <View style={[styles.portfolioBreakdown, styles.portfolioYearBlock]}>
              <Text style={styles.portfolioYearCaption}>vs start of 1Y chart (Alpaca)</Text>
              <Row label="Equity at 1Y start" value={`$${fmtMoney(yearChange.baseline)}`} />
              <View style={styles.row}>
                <Text style={styles.label}>Change vs 1Y start</Text>
                <Text
                  style={[
                    styles.value,
                    { color: yearChange.change >= 0 ? colors.profit : colors.loss },
                  ]}>
                  {formatSignedChange(yearChange.change, yearChange.pct, yearChange.showPct)}
                </Text>
              </View>
            </View>
          ) : null}
          <Text style={styles.portfolioFootnote}>
            “Start” is the first equity point Alpaca returns for that history range (same as their
            chart), not your bank deposit total.
          </Text>
          <View style={styles.periodRow}>
            {CHART_PERIODS.map((per) => (
              <TouchableOpacity
                key={per}
                activeOpacity={0.85}
                style={[styles.periodChip, chartPeriod === per && styles.periodChipOn]}
                onPress={() => setChartPeriod(per)}
                accessibilityRole="button"
                accessibilityState={{ selected: chartPeriod === per }}
                accessibilityLabel={`Chart range ${per === '1A' ? '1 year' : per}`}>
                <Text style={[styles.periodChipText, chartPeriod === per && styles.periodChipTextOn]}>
                  {per === '1A' ? '1Y' : per}
                </Text>
              </TouchableOpacity>
            ))}
          </View>
          {portfolio === undefined ? (
            <ActivityIndicator size="large" color={colors.inverseBg} style={{ marginVertical: 16 }} />
          ) : portfolio.status !== 'ok' ? (
            <Text style={styles.chartErr}>
              {portfolio.detail ?? 'Could not load portfolio history.'}
            </Text>
          ) : chartSeries.equity.length > 0 ? (
            <PortfolioChart
              equity={chartSeries.equity}
              timestamps={chartSeries.timestamps}
              width={chartWidth}
              deltaFromFirst={periodChange?.change ?? null}
            />
          ) : (
            <Text style={styles.chartMuted}>No history points yet — try another range or check your keys.</Text>
          )}
        </View>

        <View style={styles.card}>
          <Text style={styles.cardTitle}>Strategy edge</Text>
          <Text style={styles.strategyPickSub}>
            Picks the best strategy for realized profit using the same closed-trade stats as the
            performance graphs (win-rate bars, totals, profit factor).
          </Text>
          <View style={styles.analyticsChipRow}>
            {ANALYTICS_PRESETS.map((key) => (
              <TouchableOpacity
                key={`strat-${key}`}
                activeOpacity={0.85}
                style={[styles.analyticsChip, analyticsPreset === key && styles.analyticsChipOn]}
                onPress={() => setAnalyticsPreset(key)}
                accessibilityRole="button"
                accessibilityLabel={
                  key === 'all'
                    ? 'Strategy ranking all history'
                    : key === '30d'
                      ? 'Strategy ranking last 30 days'
                      : 'Strategy ranking last 90 days'
                }>
                <Text
                  style={[styles.analyticsChipText, analyticsPreset === key && styles.analyticsChipTextOn]}>
                  {key === 'all' ? 'All' : key === '30d' ? '30d' : '90d'}
                </Text>
              </TouchableOpacity>
            ))}
          </View>
          {strategyInsight.mode === 'empty' ? (
            <Text style={styles.strategyPickEmpty}>{strategyInsight.message}</Text>
          ) : (
            <>
              <Text
                style={[
                  styles.strategyPickWinner,
                  strategyInsight.mode === 'analytics' && strategyInsight.totalPnl > 0
                    ? { color: colors.profit }
                    : strategyInsight.mode === 'analytics' && strategyInsight.totalPnl < 0
                      ? { color: colors.loss }
                      : null,
                ]}>
                {strategyInsight.strategy}
              </Text>
              <Text style={styles.strategyPickMetrics}>
                {strategyInsight.mode === 'analytics'
                  ? `Total PnL $${fmtMoney(strategyInsight.totalPnl)} · Win ${(
                      strategyInsight.winRate * 100
                    ).toFixed(0)}% · PF ${
                      strategyInsight.profitFactor != null ? strategyInsight.profitFactor.toFixed(2) : '—'
                    } · ${strategyInsight.tradesWithPnl} closes · avg/trade $${fmtMoney(
                      strategyInsight.avgPnlPerTrade,
                    )}`
                  : `Total PnL $${fmtMoney(strategyInsight.totalPnl)} · Win ${(
                      strategyInsight.winRate * 100
                    ).toFixed(0)}% · n=${strategyInsight.tradesCount} · DD ${(
                      strategyInsight.drawdown * 100
                    ).toFixed(1)}% (recent snapshot)`}
              </Text>
              <Text style={styles.strategyPickWindow}>
                Window: {strategyInsight.windowLabel}
                {strategyInsight.mode === 'analytics'
                  ? ' · Ranked by total realized PnL, then profit factor, then win rate.'
                  : ''}
              </Text>
              {strategyInsight.caveat ? (
                <Text style={styles.strategyPickCaveat}>{strategyInsight.caveat}</Text>
              ) : null}
              <TouchableOpacity
                style={[styles.strategyPickApplyBtn, edgeApplyBusy ? styles.strategyPickApplyBtnBusy : null]}
                disabled={edgeApplyBusy}
                onPress={applyEdgeWinnerToAutoTrade}
                activeOpacity={0.88}
                accessibilityRole="button"
                accessibilityLabel="Apply strategy edge pick and enable auto trading"
                accessibilityHint="Enables only the top ranked strategy and turns on auto trading after confirmation">
                <Text style={styles.strategyPickApplyText}>
                  {edgeApplyBusy ? 'Applying…' : 'Apply pick & enable auto-trading'}
                </Text>
              </TouchableOpacity>
              <TouchableOpacity
                onPress={() => setAdvancedAnalyticsOpen(true)}
                activeOpacity={0.85}
                accessibilityRole="button"
                accessibilityLabel="Open advanced analytics to see performance graphs">
                <Text style={styles.strategyPickLink}>View performance graphs</Text>
              </TouchableOpacity>
            </>
          )}
        </View>

        <View style={styles.card}>
          <Text style={styles.cardTitle}>Live background</Text>
          {settings?.runtime_subsystems ? (
            <Text style={styles.liveSubsystemLine}>
              Runtime: ML {settings.runtime_subsystems.ml_enabled ? 'on' : 'off'} · Q-engine{' '}
              {settings.runtime_subsystems.qengine_enabled ? 'on' : 'off'} · Bandit{' '}
              {settings.runtime_subsystems.bandit_enabled ? 'on' : 'off'}
            </Text>
          ) : null}
          {Object.keys(trader ?? {}).length > 0 ? (
            <>
              <Row
                label="Order mode (loop)"
                value={
                  trader?.order_mode
                    ? String(trader.order_mode).toUpperCase()
                    : '—'
                }
              />
              <Row label="Last signal" value={trader?.signal ?? '—'} />
              <Row label="Strategy" value={trader?.strategy_profile ?? '—'} />
              <Row label="Bars" value={trader?.bars != null ? String(trader.bars) : '—'} />
              <Row
                label="Position"
                value={trader?.position_qty != null ? String(trader.position_qty) : '—'}
              />
              <RowMultiline label="Last note" value={trader?.note ?? '—'} />
              {trader?.hint ? (
                <View style={styles.traderHintWrap}>
                  <Text style={styles.traderHintLabel}>Hint</Text>
                  <Text style={styles.traderHint}>{trader.hint}</Text>
                </View>
              ) : null}
            </>
          ) : null}
          {activity ? (
            <View style={styles.liveFeedWrap}>
              <LiveActivityFeed
                events={activity.events}
                pollIntervalSec={activity.poll_interval_sec}
                width={chartWidth}
              />
            </View>
          ) : (
            <Text style={styles.chartMuted}>Activity stream unavailable</Text>
          )}
        </View>

        {insights ? (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>Trading insights</Text>
            <Text style={styles.liveBgSub}>
              Regime {String(insights.regime.regime)} on{' '}
              {String(insights.regime.symbol ?? '')} · {insights.broker_mode}
            </Text>
            <Text style={styles.liveBgSub}>
              Parity {insights.paper_live_parity.all_checks_pass ? 'passing' : 'needs attention'} · feed{' '}
              {insights.paper_live_parity.alpaca_stock_feed}
            </Text>
            <Text style={styles.liveBgSub}>
              Execution (bundle): {insights.slippage.trades_with_fill} fills · avg{' '}
              {insights.slippage.avg_slippage_bps > 0 ? '+' : ''}
              {insights.slippage.avg_slippage_bps.toFixed(1)} bps
            </Text>
          </View>
        ) : null}

        <View style={styles.card}>
          <Text style={styles.cardTitle}>Account</Text>
          <Row label="Equity" value={`$${fmtMoney(account?.equity)}`} />
          <Row label="Cash" value={`$${fmtMoney(account?.cash)}`} />
          <Row label="Buying power" value={`$${fmtMoney(account?.buying_power)}`} />
          <Row label="Broker" value={brokerDataLabel || '—'} />
          <Row label="Live toggle" value={settingsModeLabel || '—'} />
          <View style={styles.holdingsBlock}>
            <Text style={styles.holdingsSectionLabel}>Holdings</Text>
            {openPositionRows.length === 0 ? (
              <Text style={styles.holdingsEmpty}>None</Text>
            ) : (
              openPositionRows.map(({ sym, q, unrealizedPl }) => (
                <View key={sym} style={styles.positionRow}>
                  <View style={styles.positionMeta}>
                    <Text style={styles.positionSym}>{sym}</Text>
                    <Text style={styles.positionQty}>Qty {q}</Text>
                    {unrealizedPl != null ? (
                      <Text
                        style={[
                          styles.positionUpl,
                          unrealizedPl >= 0 ? styles.slippageGood : styles.slippageBad,
                        ]}>
                        U/P ${fmtMoney(unrealizedPl)}
                      </Text>
                    ) : null}
                  </View>
                  <TouchableOpacity
                    style={[styles.sellChip, sellBusySym !== null ? styles.sellChipBusy : null]}
                    disabled={sellBusySym !== null}
                    onPress={() => requestSellPosition(sym, q)}
                    accessibilityRole="button"
                    accessibilityLabel={`Sell ${sym}`}>
                    <Text style={styles.sellChipText}>
                      {sellBusySym === sym ? '…' : 'Sell'}
                    </Text>
                  </TouchableOpacity>
                </View>
              ))
            )}
          </View>
          <View style={styles.scannerExitToggleRow}>
            <View style={styles.scannerExitToggleTextCol}>
              <Text style={styles.scannerExitToggleTitle}>Auto-close on scanner SELL</Text>
              <Text style={styles.scannerExitToggleHint}>
                Runs each loop while auto-trading is on.
              </Text>
            </View>
            <Switch
              trackColor={autoSwitchTrack}
              thumbColor={colors.surface}
              value={settings?.auto_sell_scanner_signal === true}
              disabled={autoSellScannerBusy || !settings}
              onValueChange={onToggleAutoSellScanner}
              accessibilityLabel="Auto-close long positions when scanner signals sell"
            />
          </View>
          <TouchableOpacity
            style={[styles.scannerExitBtn, scannerExitBusy ? styles.scannerExitBtnBusy : null]}
            disabled={scannerExitBusy}
            onPress={requestScannerExitNow}
            accessibilityRole="button"
            accessibilityLabel="Run scanner exits now">
            <Text style={styles.scannerExitBtnText}>
              {scannerExitBusy ? 'Running…' : 'Run scanner exits now'}
            </Text>
          </TouchableOpacity>
          <Row label="Default symbol" value={settings?.default_symbol ?? '—'} />
        </View>

        <View style={styles.advancedBlock}>
          <TouchableOpacity
            style={styles.advancedHeaderBtn}
            onPress={() => setAdvancedAnalyticsOpen((o) => !o)}
            activeOpacity={0.85}
            accessibilityRole="button"
            accessibilityState={{ expanded: advancedAnalyticsOpen }}
            accessibilityLabel={
              advancedAnalyticsOpen ? 'Hide advanced analytics' : 'Show advanced analytics'
            }
            accessibilityHint="Win rates, exit attribution, slippage, and per-strategy detail">
            <View style={styles.advancedHeaderTextCol}>
              <Text style={styles.advancedHeaderTitle}>Advanced analytics</Text>
              <Text style={styles.advancedHeaderSub}>
                Win rates, attribution, slippage, per-strategy detail
              </Text>
            </View>
            <View style={styles.advancedHeaderIconWrap} accessibilityElementsHidden>
              <MaterialIcons
                name={advancedAnalyticsOpen ? 'expand-less' : 'expand-more'}
                size={28}
                color={colors.muted}
              />
            </View>
          </TouchableOpacity>
        </View>

        {advancedAnalyticsOpen ? (
          <>
        <Text style={styles.section}>Performance by strategy</Text>
        <Text style={styles.sectionHint}>
          Open positions: {openPositionsCount} · Closed trades: {closedTradesCount}
          {closedTradesCount === 0
            ? ' · Win rate stays 0% until a SELL or trailing/time-stop closes a position.'
            : ''}
        </Text>
        <View style={styles.analyticsChipRow}>
          {ANALYTICS_PRESETS.map((key) => (
            <TouchableOpacity
              key={key}
              activeOpacity={0.85}
              style={[styles.analyticsChip, analyticsPreset === key && styles.analyticsChipOn]}
              onPress={() => setAnalyticsPreset(key)}
              accessibilityRole="button"
              accessibilityLabel={
                key === 'all' ? 'All history' : key === '30d' ? 'Last 30 days' : 'Last 90 days'
              }>
              <Text
                style={[styles.analyticsChipText, analyticsPreset === key && styles.analyticsChipTextOn]}>
                {key === 'all' ? 'All' : key === '30d' ? '30d' : '90d'}
              </Text>
            </TouchableOpacity>
          ))}
        </View>
        {analyticsMeta ? (
          <Text style={styles.sectionHint}>
            {analyticsMeta.broker_mode.toUpperCase()} · win/loss and averages from trades with PnL
            {analyticsMeta.window?.start
              ? ` · ${formatAppDateFromApiHint(analyticsMeta.window.start)} → ${formatAppDateFromApiHint(
                  (analyticsMeta.window.end ?? '').trim() || analyticsMeta.window.start,
                )}`
              : ''}
          </Text>
        ) : null}
        <PnlAttributionDonut data={exitAttribution} />
        {slippage && slippage.trades_with_fill > 0 ? (
          <View style={styles.slippageStrip}>
            <View style={styles.slippageHeaderRow}>
              <Text style={styles.slippageTitle}>Execution quality · 7d</Text>
              <Text
                style={[
                  styles.slippageMain,
                  slippage.avg_slippage_bps <= 0 ? styles.slippageGood : styles.slippageBad,
                ]}>
                {slippage.avg_slippage_bps > 0 ? '+' : ''}
                {slippage.avg_slippage_bps.toFixed(1)} bps avg
              </Text>
            </View>
            <Text style={styles.slippageSub}>
              {slippage.trades_with_fill} fills · median{' '}
              {slippage.median_slippage_bps > 0 ? '+' : ''}
              {slippage.median_slippage_bps.toFixed(1)} bps
            </Text>
            {slippage.by_execution_path.length > 0 ? (
              <View style={styles.slippagePathRow}>
                {slippage.by_execution_path.slice(0, 3).map((row) => (
                  <View key={row.execution_path} style={styles.slippagePathChip}>
                    <Text style={styles.slippagePathLabel}>{row.execution_path}</Text>
                    <Text
                      style={[
                        styles.slippagePathValue,
                        row.avg_slippage_bps <= 0 ? styles.slippageGood : styles.slippageBad,
                      ]}>
                      {row.avg_slippage_bps > 0 ? '+' : ''}
                      {row.avg_slippage_bps.toFixed(1)} bps · {row.trades}
                    </Text>
                  </View>
                ))}
              </View>
            ) : null}
          </View>
        ) : null}
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          showsVerticalScrollIndicator={false}
          nestedScrollEnabled
          contentContainerStyle={styles.perfCarousel}
          style={styles.perfCarouselOuter}>
          {perfAnalytics && perfAnalytics.length > 0
            ? perfAnalytics.map((row) => {
                const leg = perfByKey[row.strategy];
                const wr = row.win_rate;
                const pfTxt = row.profit_factor != null ? row.profit_factor.toFixed(2) : '—';
                const regimeLine =
                  row.by_regime.length > 0
                    ? row.by_regime
                        .slice(0, 3)
                        .map((g) => `${g.regime}: ${g.trades}${g.pnl_sum !== 0 ? ` (${g.pnl_sum >= 0 ? '+' : ''}${g.pnl_sum.toFixed(0)})` : ''}`)
                        .join(' · ')
                    : 'No regime tags on trades';
                return (
                  <View
                    key={row.strategy}
                    style={[
                      styles.perfCardWide,
                      strategyInsight.mode !== 'empty' && strategyInsight.strategy === row.strategy
                        ? styles.perfCardBestPick
                        : null,
                    ]}>
                    <Text style={styles.strat}>{row.strategy}</Text>
                    <View style={styles.perfWinBarTrack}>
                      <View
                        style={[
                          styles.perfWinBarSeg,
                          styles.perfWinBarWin,
                          { flex: Math.max(0.06, wr) },
                        ]}
                      />
                      <View
                        style={[
                          styles.perfWinBarSeg,
                          styles.perfWinBarLoss,
                          { flex: Math.max(0.06, 1 - wr) },
                        ]}
                      />
                    </View>
                    <Text style={styles.stratMeta}>
                      Win rate {(wr * 100).toFixed(0)}% · W {row.wins} / L {row.losses} · trades w/ PnL{' '}
                      {row.trades_with_pnl} (sample {row.sample_trades})
                    </Text>
                    <Text style={styles.stratMeta}>
                      Avg / trade {row.avg_pnl_per_trade.toFixed(2)} · Avg win {row.avg_win?.toFixed(2) ?? '—'} ·
                      Avg loss {row.avg_loss?.toFixed(2) ?? '—'}
                    </Text>
                    <Text style={styles.stratMeta}>
                      Profit factor {pfTxt} · Total PnL {row.total_pnl.toFixed(2)}
                    </Text>
                    {leg ? (
                      <Text style={styles.stratMetaMuted}>
                        Recent-window snapshot: DD {(leg.drawdown * 100).toFixed(1)}% · n={leg.trades_count}
                      </Text>
                    ) : null}
                    <Text style={styles.stratMetaSmall}>Regimes: {regimeLine}</Text>
                  </View>
                );
              })
            : perf.map((row) => (
                <View
                  key={row.strategy}
                  style={[
                    styles.perfCard,
                    strategyInsight.mode !== 'empty' && strategyInsight.strategy === row.strategy
                      ? styles.perfCardBestPick
                      : null,
                  ]}>
                  <Text style={styles.strat}>{row.strategy}</Text>
                  <Text style={styles.stratMeta}>
                    Win {(row.win_rate * 100).toFixed(0)}% · DD {(row.drawdown * 100).toFixed(1)}% · PnL{' '}
                    {row.total_pnl.toFixed(2)} · n={row.trades_count}
                  </Text>
                </View>
              ))}
        </ScrollView>
          </>
        ) : null}
        </ScrollView>
        <DashboardAiChat openaiConfigured={!!settings?.ai_learning?.openai_configured} />
    </SafeAreaView>
  );
}

function createDashboardStyles(c: TradingPalette) {
  return StyleSheet.create({
  safe: { flex: 1, backgroundColor: c.bg },
  content: { paddingHorizontal: 20, paddingTop: 8 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 8 },
  connFailWrap: { paddingHorizontal: 24 },
  connFailErr: { color: c.textSecondary, fontSize: 14, textAlign: 'center' },
  connFailTip: {
    color: c.mutedLight,
    fontSize: 12,
    textAlign: 'center',
    lineHeight: 18,
    marginTop: 4,
  },
  muted: { color: c.muted, marginTop: 8, fontSize: 15 },
  hint: { color: c.mutedLight, fontSize: 12 },
  title: {
    color: c.text,
    fontSize: 34,
    fontWeight: '700',
    letterSpacing: -0.8,
  },
  subtitle: {
    color: c.muted,
    marginBottom: 0,
    marginTop: 2,
    fontSize: 17,
    fontWeight: '500',
  },
  subtitleRow: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginTop: 2 },
  envPill: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: TradingRadii.pill,
    borderWidth: StyleSheet.hairlineWidth,
  },
  envPillPaper: {
    backgroundColor: c.surface2,
    borderColor: c.border,
  },
  envPillLive: {
    backgroundColor: c.surface2,
    borderColor: c.warning,
  },
  envPillText: { fontSize: 11, fontWeight: '800', letterSpacing: 0.6, color: c.text },
  titleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: 24,
    gap: 12,
  },
  titleBlock: {
    flex: 1,
    minWidth: 0,
  },
  dataFresh: {
    color: c.mutedLight,
    fontSize: 12,
    marginTop: 6,
    fontVariant: ['tabular-nums'],
  },
  headerActions: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  guideBtn: {
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: TradingRadii.pill,
    backgroundColor: c.surface2,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
  },
  guideBtnText: {
    color: c.text,
    fontSize: 13,
    fontWeight: '700',
  },
  profileOrb: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: c.surface2,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
    alignItems: 'center',
    justifyContent: 'center',
  },
  profileOrbText: {
    color: c.text,
    fontSize: 17,
    fontWeight: '800',
  },
  err: { color: c.textSecondary, marginBottom: 10, fontSize: 14 },
  advancedBlock: { marginTop: 4, marginBottom: 8 },
  advancedHeaderBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: 14,
    paddingHorizontal: 4,
    minHeight: TradingSpacing.minTouch,
    backgroundColor: c.surface2,
    borderRadius: TradingRadii.card,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
  },
  advancedHeaderTextCol: { flex: 1, minWidth: 0, paddingRight: 12 },
  advancedHeaderTitle: { color: c.text, fontSize: 16, fontWeight: '700' },
  advancedHeaderSub: { color: c.muted, fontSize: 13, marginTop: 4, lineHeight: 18 },
  advancedHeaderIconWrap: { width: TradingSpacing.minTouch, height: TradingSpacing.minTouch, alignItems: 'center', justifyContent: 'center' },
  marketHoursBar: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 10,
    marginBottom: 14,
    paddingVertical: 10,
    paddingHorizontal: 12,
    borderRadius: TradingRadii.card,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
    backgroundColor: c.surface2,
  },
  marketHoursBarOpen: {
    borderColor: c.profit,
  },
  marketHoursBarClosed: {},
  marketHoursDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    marginTop: 5,
  },
  marketHoursDotOpen: { backgroundColor: c.profit },
  marketHoursDotClosed: { backgroundColor: c.muted },
  marketHoursTextCol: { flex: 1, minWidth: 0 },
  marketHoursHeadline: {
    color: c.text,
    fontSize: 15,
    fontWeight: '700',
  },
  marketHoursDetail: {
    marginTop: 4,
    color: c.textSecondary,
    fontSize: 12,
    lineHeight: 17,
  },
  banner: {
    backgroundColor: c.surface2,
    borderRadius: TradingRadii.card,
    padding: 14,
    marginBottom: 14,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
  },
  bannerTitle: {
    color: c.text,
    fontSize: 15,
    fontWeight: '700',
    marginBottom: 6,
  },
  bannerBody: {
    color: c.textSecondary,
    fontSize: 13,
    lineHeight: 18,
  },
  autoToggleBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: 14,
    paddingVertical: 4,
  },
  autoToggleLabel: {
    color: c.text,
    fontSize: 17,
    fontWeight: '700',
  },
  autoToggleRight: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  autoToggleState: {
    color: c.muted,
    fontSize: 13,
    fontWeight: '600',
    width: 28,
    textAlign: 'right',
  },
  card: {
    backgroundColor: c.surface,
    borderRadius: TradingRadii.card,
    padding: 18,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
    marginBottom: 16,
  },
  cardTitle: {
    color: c.muted,
    fontSize: 11,
    fontWeight: '600',
    letterSpacing: 1,
    textTransform: 'uppercase',
    marginBottom: 8,
  },
  strategyPickSub: {
    color: c.mutedLight,
    fontSize: 12,
    lineHeight: 17,
    marginTop: -4,
    marginBottom: 10,
  },
  strategyPickWinner: {
    color: c.text,
    fontSize: 20,
    fontWeight: '700',
    letterSpacing: -0.3,
    marginBottom: 6,
  },
  strategyPickMetrics: {
    color: c.muted,
    fontSize: 14,
    fontWeight: '500',
    lineHeight: 20,
    fontVariant: ['tabular-nums'],
  },
  strategyPickWindow: {
    color: c.mutedLight,
    fontSize: 12,
    lineHeight: 17,
    marginTop: 10,
  },
  strategyPickCaveat: {
    color: c.mutedLight,
    fontSize: 12,
    lineHeight: 17,
    marginTop: 10,
    fontStyle: 'italic',
  },
  strategyPickEmpty: {
    color: c.muted,
    fontSize: 14,
    lineHeight: 20,
  },
  strategyPickLink: {
    color: c.inverseBg,
    fontSize: 14,
    fontWeight: '600',
    marginTop: 14,
  },
  strategyPickApplyBtn: {
    marginTop: 16,
    backgroundColor: c.inverseBg,
    paddingVertical: 12,
    paddingHorizontal: 14,
    borderRadius: TradingRadii.card,
    alignItems: 'center',
  },
  strategyPickApplyBtnBusy: {
    opacity: 0.65,
  },
  strategyPickApplyText: {
    color: c.inverseText,
    fontSize: 15,
    fontWeight: '700',
  },
  liveBgSub: {
    color: c.muted,
    fontSize: 12,
    lineHeight: 17,
    marginTop: -4,
    marginBottom: 12,
  },
  liveSubsystemLine: {
    color: c.muted,
    fontSize: 11,
    lineHeight: 15,
    marginTop: -8,
    marginBottom: 10,
  },
  liveFeedWrap: {
    marginTop: 8,
    paddingTop: 12,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: c.border,
  },
  dailyChange: {
    fontSize: 18,
    fontWeight: '700',
    letterSpacing: -0.4,
    marginBottom: 10,
    fontVariant: ['tabular-nums'],
  },
  dailyMuted: {
    fontSize: 13,
    color: c.muted,
    marginBottom: 10,
  },
  portfolioBreakdown: {
    marginBottom: 6,
    paddingTop: 4,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: c.border,
  },
  portfolioYearBlock: {
    marginTop: 10,
    paddingTop: 12,
  },
  portfolioYearCaption: {
    color: c.muted,
    fontSize: 11,
    fontWeight: '600',
    textTransform: 'uppercase',
    letterSpacing: 0.6,
    marginBottom: 8,
  },
  portfolioFootnote: {
    color: c.mutedLight,
    fontSize: 11,
    lineHeight: 15,
    marginBottom: 12,
    marginTop: 4,
  },
  periodRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
    marginBottom: 14,
  },
  periodChip: {
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: TradingRadii.pill,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
    backgroundColor: c.bg,
  },
  periodChipOn: {
    borderColor: c.inverseBg,
    backgroundColor: c.inverseBg,
  },
  periodChipText: {
    color: c.textSecondary,
    fontSize: 13,
    fontWeight: '600',
  },
  periodChipTextOn: { color: c.inverseText },
  analyticsChipRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
    marginBottom: 10,
    marginTop: -4,
  },
  analyticsChip: {
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: TradingRadii.pill,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
    backgroundColor: c.bg,
  },
  analyticsChipOn: {
    borderColor: c.inverseBg,
    backgroundColor: c.inverseBg,
  },
  analyticsChipText: {
    color: c.textSecondary,
    fontSize: 13,
    fontWeight: '600',
  },
  analyticsChipTextOn: { color: c.inverseText },
  chartErr: { color: c.warning, fontSize: 13, lineHeight: 19 },
  chartMuted: { color: c.muted, fontSize: 14, marginTop: 4 },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    marginVertical: 5,
    gap: 12,
  },
  label: {
    color: c.muted,
    fontSize: 15,
    flexShrink: 0,
    maxWidth: '42%',
  },
  value: {
    color: c.text,
    fontSize: 15,
    fontWeight: '600',
    flex: 1,
    flexShrink: 1,
    textAlign: 'right',
  },
  rowMultiline: {
    marginTop: 10,
    marginBottom: 4,
    gap: 8,
  },
  holdingsBlock: {
    marginTop: 10,
    marginBottom: 8,
    gap: 10,
  },
  holdingsSectionLabel: {
    color: c.muted,
    fontSize: 15,
    flexShrink: 0,
    maxWidth: '100%',
  },
  holdingsEmpty: {
    color: c.textSecondary,
    fontSize: 14,
    lineHeight: 21,
  },
  positionRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
    paddingVertical: 8,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: c.border,
  },
  positionMeta: {
    flex: 1,
    minWidth: 0,
    gap: 2,
  },
  positionSym: {
    color: c.text,
    fontSize: 16,
    fontWeight: '700',
  },
  positionQty: {
    color: c.muted,
    fontSize: 13,
    fontVariant: ['tabular-nums'],
  },
  positionUpl: {
    fontSize: 13,
    fontWeight: '600',
    fontVariant: ['tabular-nums'],
  },
  sellChip: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: TradingRadii.pill,
    backgroundColor: c.loss,
    minWidth: 72,
    alignItems: 'center',
  },
  sellChipBusy: {
    opacity: 0.55,
  },
  sellChipText: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: '800',
  },
  scannerExitToggleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
    marginTop: 8,
    paddingTop: 12,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: c.border,
  },
  scannerExitToggleTextCol: {
    flex: 1,
    minWidth: 0,
    gap: 4,
  },
  scannerExitToggleTitle: {
    color: c.text,
    fontSize: 15,
    fontWeight: '600',
  },
  scannerExitToggleHint: {
    color: c.mutedLight,
    fontSize: 12,
    lineHeight: 17,
  },
  scannerExitBtn: {
    marginTop: 12,
    paddingVertical: 12,
    paddingHorizontal: 14,
    borderRadius: TradingRadii.card,
    backgroundColor: c.surface2,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
    alignItems: 'center',
  },
  scannerExitBtnBusy: {
    opacity: 0.65,
  },
  scannerExitBtnText: {
    color: c.text,
    fontSize: 15,
    fontWeight: '700',
  },
  valueMultiline: {
    color: c.text,
    fontSize: 14,
    fontWeight: '500',
    lineHeight: 21,
  },
  traderHintWrap: {
    marginTop: 12,
    gap: 6,
  },
  traderHintLabel: {
    color: c.muted,
    fontSize: 15,
  },
  traderHint: {
    color: c.muted,
    fontSize: 13,
    lineHeight: 19,
  },
  section: {
    color: c.muted,
    fontSize: 11,
    fontWeight: '600',
    letterSpacing: 1,
    textTransform: 'uppercase',
    marginBottom: 10,
    marginTop: 8,
  },
  sectionHint: {
    color: c.mutedLight,
    fontSize: 12,
    lineHeight: 17,
    marginTop: -4,
    marginBottom: 10,
  },
  slippageStrip: {
    marginTop: 12,
    marginBottom: 12,
    padding: 14,
    borderRadius: TradingRadii.card,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
    backgroundColor: c.surface,
    gap: 6,
  },
  slippageHeaderRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  slippageTitle: {
    color: c.mutedLight,
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 0.5,
    textTransform: 'uppercase',
  },
  slippageMain: {
    fontSize: 14,
    fontWeight: '700',
    fontVariant: ['tabular-nums'],
  },
  slippageSub: {
    color: c.mutedLight,
    fontSize: 12,
  },
  slippagePathRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 6,
    marginTop: 4,
  },
  slippagePathChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: TradingRadii.pill,
    backgroundColor: c.surface2,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
  },
  slippagePathLabel: {
    color: c.muted,
    fontSize: 11,
    fontWeight: '600',
  },
  slippagePathValue: {
    fontSize: 11,
    fontWeight: '700',
    fontVariant: ['tabular-nums'],
  },
  slippageGood: { color: c.profit },
  slippageBad: { color: c.loss },
  perfCarouselOuter: {
    marginBottom: 8,
    marginHorizontal: -20,
  },
  perfCarousel: {
    flexDirection: 'row',
    paddingHorizontal: 20,
    paddingBottom: 6,
    gap: 12,
  },
  perfCard: {
    width: 232,
    padding: 16,
    borderRadius: TradingRadii.card,
    backgroundColor: c.bg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
    flexGrow: 0,
  },
  perfCardWide: {
    width: 288,
    padding: 16,
    borderRadius: TradingRadii.card,
    backgroundColor: c.bg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: c.border,
    flexGrow: 0,
  },
  perfCardBestPick: {
    borderColor: c.profit,
    borderWidth: 2,
  },
  perfWinBarTrack: {
    flexDirection: 'row',
    height: 5,
    borderRadius: 3,
    overflow: 'hidden',
    marginTop: 10,
    marginBottom: 4,
  },
  perfWinBarSeg: { minWidth: 3 },
  perfWinBarWin: { backgroundColor: c.profit },
  perfWinBarLoss: { backgroundColor: c.loss },
  strat: { color: c.text, fontWeight: '600', fontSize: 16, textTransform: 'capitalize' },
  stratMeta: { color: c.muted, fontSize: 13, marginTop: 6, lineHeight: 18 },
  stratMetaMuted: {
    color: c.mutedLight,
    fontSize: 12,
    marginTop: 6,
    lineHeight: 17,
  },
  stratMetaSmall: {
    color: c.mutedLight,
    fontSize: 11,
    marginTop: 8,
    lineHeight: 16,
  },
  });
}
