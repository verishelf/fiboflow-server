import { useFocusEffect } from '@react-navigation/native';
import { useRouter } from 'expo-router';
import React, { useCallback, useMemo, useState } from 'react';
import {
    ActivityIndicator,
    Alert,
    RefreshControl,
    ScrollView,
    StyleSheet,
    Switch,
    Text,
    TouchableOpacity,
    useWindowDimensions,
    View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { DashboardAiChat } from '@/components/trading/DashboardAiChat';
import { LiveActivityFeed } from '@/components/trading/LiveActivityFeed';
import { PortfolioChart } from '@/components/trading/PortfolioChart';
import { StockMarquee } from '@/components/trading/StockMarquee';
import {
    formatApiError,
    getAccount,
    getApiBaseUrl,
    getPerformance,
    getPerformanceAnalytics,
    getPortfolioHistory,
    getPositions,
    getSettings,
    getTraderActivity,
    getTraderStatus,
    setAutoTrade
} from '@/lib/api';
import { useRefreshOnAppActive } from '@/lib/sync-hooks';
import { useTabScreenBottomPadding } from '@/lib/tab-safe-area';
import { getUsEquityMarketSummary } from '@/lib/usMarketHours';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type {
    AccountInfo,
    AppSettingsResponse,
    PerformanceAnalyticsWindowMeta,
    PerformanceRow,
    PortfolioHistoryResponse,
    PositionRow,
    StrategyAnalyticsRow,
    TraderActivityResponse,
    TraderStatusSnapshot,
} from '@/lib/types';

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

function formatSignedChange(change: number, pct: number): string {
  const money = Math.abs(change).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const pabs = Math.abs(pct).toFixed(2);
  const sign = change >= 0 ? '+' : '−';
  const ps = pct >= 0 ? '+' : '−';
  return `${sign}$${money} (${ps}${pabs}%)`;
}

function equityDeltaVsFirstPoint(
  ph: PortfolioHistoryResponse | undefined,
  currentEquity: number,
): { change: number; pct: number; baseline: number } | null {
  if (!ph || ph.status !== 'ok' || ph.equity.length === 0 || !Number.isFinite(currentEquity)) return null;
  const baseline = ph.equity[0];
  if (!Number.isFinite(baseline) || Math.abs(baseline) < 1e-9) return null;
  const change = currentEquity - baseline;
  const pct = (change / baseline) * 100;
  return { change, pct, baseline };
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
  const [analyticsMeta, setAnalyticsMeta] = useState<{
    broker_mode: string;
    date: string;
    window?: PerformanceAnalyticsWindowMeta | null;
  } | null>(null);
  const [analyticsPreset, setAnalyticsPreset] = useState<AnalyticsPreset>('all');
  const [lastRefresh, setLastRefresh] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [autoBusy, setAutoBusy] = useState(false);
  const [chartPeriod, setChartPeriod] = useState<(typeof CHART_PERIODS)[number]>('1D');
  const [portfolio, setPortfolio] = useState<PortfolioHistoryResponse | undefined>(undefined);
  /** Alpaca 1Y (1A) series for “vs start of year chart” when a shorter range is selected. */
  const [portfolioYear, setPortfolioYear] = useState<PortfolioHistoryResponse | undefined>(undefined);
  const { width: windowWidth } = useWindowDimensions();
  const chartWidth = chartInnerWidth(windowWidth);
  /** Space above the native tab bar + home indicator so the last cards aren’t clipped. */
  const scrollBottomPadding = useTabScreenBottomPadding();

  const load = useCallback(async () => {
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

      const analyticsParams =
        analyticsPreset === 'all'
          ? { limit: 600 }
          : { limit: 600, days: analyticsPreset === '30d' ? 30 : 90 };

      const [a, p, s, ph, phYear, posRows, act, pa] = await Promise.all([
        getAccount(),
        getPerformance(),
        getSettings(),
        histPromises[0],
        histPromises[1],
        getPositions().catch(() => [] as PositionRow[]),
        getTraderActivity().catch(() => ({ poll_interval_sec: 30, events: [] })),
        getPerformanceAnalytics(analyticsParams).catch(() => null),
      ]);
      setAccount(a);
      setSettings(s);
      setPositions(Array.isArray(posRows) ? posRows : []);
      setPerf(Array.isArray(p) ? p : [p]);
      setPortfolio(ph);
      setPortfolioYear(chartPeriod === '1A' ? ph : phYear ?? undefined);
      setActivity(act);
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
      try {
        setTrader(await getTraderStatus());
      } catch {
        setTrader(null);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load');
    } finally {
      setLastRefresh(
        new Date().toLocaleTimeString(undefined, {
          hour: 'numeric',
          minute: '2-digit',
          second: '2-digit',
        }),
      );
      setLoading(false);
      setRefreshing(false);
    }
  }, [chartPeriod, analyticsPreset]);

  useFocusEffect(
    useCallback(() => {
      load();
      const id = setInterval(load, 5000);
      return () => clearInterval(id);
    }, [load]),
  );

  useRefreshOnAppActive(load);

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

  /** Alpaca open positions — same account mode as equity (refreshes with pull / 5s interval). */
  const holdingsLine = useMemo(() => {
    if (!positions.length) return 'None';
    const rows = positions
      .map((row) => {
        const q = parseFloat(row.qty);
        if (!Number.isFinite(q) || Math.abs(q) < 1e-9) return null;
        const sym = (row.symbol ?? '').trim();
        if (!sym) return null;
        return { sym, q };
      })
      .filter((x): x is { sym: string; q: number } => x != null)
      .sort((a, b) => a.sym.localeCompare(b.sym));
    if (!rows.length) return 'None';
    return rows.map((r) => `${r.sym} ${r.q}`).join(', ');
  }, [positions]);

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
    return (
      <SafeAreaView style={styles.safe}>
        <View style={styles.center}>
          <ActivityIndicator color={colors.inverseBg} />
          <Text style={styles.muted}>Connecting…</Text>
          <Text style={styles.hint}>{getApiBaseUrl()}</Text>
        </View>
      </SafeAreaView>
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
            <Text style={styles.subtitle}>Trading</Text>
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
                } catch (e) {
                  Alert.alert('Auto-trading', formatApiError(e));
                } finally {
                  setAutoBusy(false);
                }
              }}
              trackColor={autoSwitchTrack}
              thumbColor={colors.bg}
              ios_backgroundColor={colors.border}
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
              {CHART_PNL_LABEL[chartPeriod]} {formatSignedChange(periodChange.change, periodChange.pct)}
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
                  {formatSignedChange(periodChange.change, periodChange.pct)}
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
                  {formatSignedChange(yearChange.change, yearChange.pct)}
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
                onPress={() => setChartPeriod(per)}>
                <Text style={[styles.periodChipText, chartPeriod === per && styles.periodChipTextOn]}>
                  {per === '1A' ? '1Y' : per}
                </Text>
              </TouchableOpacity>
            ))}
          </View>
          {portfolio === undefined ? (
            <ActivityIndicator color={colors.inverseBg} style={{ marginVertical: 16 }} />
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
          <Text style={styles.cardTitle}>Live background</Text>
          <Text style={styles.liveBgSub}>
            Server trading loop — same rhythm as your poll interval in server config.
          </Text>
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

        <View style={styles.card}>
          <Text style={styles.cardTitle}>Account</Text>
          <Row label="Equity" value={`$${fmtMoney(account?.equity)}`} />
          <Row label="Cash" value={`$${fmtMoney(account?.cash)}`} />
          <Row label="Buying power" value={`$${fmtMoney(account?.buying_power)}`} />
          <Row label="Broker" value={brokerDataLabel || '—'} />
          <Row label="Live toggle" value={settingsModeLabel || '—'} />
          <RowMultiline label="Holdings" value={holdingsLine} />
          <Row label="Default symbol" value={settings?.default_symbol ?? '—'} />
        </View>

        <Text style={styles.section}>Performance by strategy</Text>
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
              ? ` · ${analyticsMeta.window.start.slice(0, 10)} → ${(analyticsMeta.window.end ?? '').slice(0, 10)}`
              : ''}
          </Text>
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
                  <View key={row.strategy} style={styles.perfCardWide}>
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
                <View key={row.strategy} style={styles.perfCard}>
                  <Text style={styles.strat}>{row.strategy}</Text>
                  <Text style={styles.stratMeta}>
                    Win {(row.win_rate * 100).toFixed(0)}% · DD {(row.drawdown * 100).toFixed(1)}% · PnL{' '}
                    {row.total_pnl.toFixed(2)} · n={row.trades_count}
                  </Text>
                </View>
              ))}
        </ScrollView>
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
  liveBgSub: {
    color: c.muted,
    fontSize: 12,
    lineHeight: 17,
    marginTop: -4,
    marginBottom: 12,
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
