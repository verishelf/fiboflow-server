import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import Slider from '@react-native-community/slider';
import React, { useCallback, useMemo, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Switch, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { StrategyToggle } from '@/components/trading/StrategyToggle';
import {
  formatApiError,
  getApiBaseUrl,
  getSettings,
  getStrategyEngineEvaluate,
  patchSettings,
  postStrategyEngineBacktest,
} from '@/lib/api';
import { useFocusRefresh, useRefreshOnAppActive } from '@/lib/sync-hooks';
import { useTabScreenBottomPadding } from '@/lib/tab-safe-area';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type {
  AppSettingsResponse,
  SettingsPatch,
  StrategyEngineConfig,
  StrategyEngineEvaluateResponse,
  StrategyToggles,
} from '@/lib/types';

const STRATEGY_LABELS: Record<string, string> = {
  breakout: 'Breakout',
  momentum: 'Momentum',
  scalping: 'Scalping',
  range: 'Range',
  gap: 'Gap',
  pullback: 'Pullback',
};

function mergeEnginePatch(
  base: StrategyEngineConfig,
  patch: NonNullable<SettingsPatch['strategy_engine']>,
): StrategyEngineConfig {
  const toggles =
    patch.toggles != null ? { ...base.toggles, ...patch.toggles } : base.toggles;
  return {
    ...base,
    ...patch,
    toggles,
  };
}

function engineFromSettings(s: AppSettingsResponse | null): StrategyEngineConfig {
  const raw = s?.strategy_engine;
  if (!raw || typeof raw !== 'object') return defaultEngine();
  return mergeEnginePatch(defaultEngine(), raw as NonNullable<SettingsPatch['strategy_engine']>);
}

function coreStrategiesFromSettings(s: AppSettingsResponse | null): StrategyToggles {
  if (!s?.strategies) {
    return { standard: true, fibonacci: true, hybrid: false, ai_scanner: true };
  }
  const st = s.strategies;
  return {
    standard: st.standard ?? true,
    fibonacci: st.fibonacci ?? true,
    hybrid: st.hybrid ?? false,
    ai_scanner: st.ai_scanner ?? true,
  };
}

function defaultEngine(): StrategyEngineConfig {
  return {
    mode: 'manual',
    auto_execute: false,
    toggles: {
      breakout: false,
      momentum: false,
      scalping: false,
      range: false,
      gap: false,
      pullback: false,
    },
    daily_loss_limit_pct: 5,
    max_risk_per_trade_pct: 0.2,
    rr_ratio: 2,
    enforce_liquidity: true,
  };
}

export default function StrategyPanelScreen() {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);
  const scrollBottomPad = useTabScreenBottomPadding();

  const [settings, setSettings] = useState<AppSettingsResponse | null>(null);
  const [evalResult, setEvalResult] = useState<StrategyEngineEvaluateResponse | null>(null);
  /** Local overlay so controlled switches don’t snap back while PATCH is in flight. */
  const [enginePending, setEnginePending] = useState<StrategyEngineConfig | null>(null);
  const [strategiesPending, setStrategiesPending] = useState<StrategyToggles | null>(null);
  const [backtestSym, setBacktestSym] = useState('AAPL');
  const [backtestResult, setBacktestResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const engine = enginePending ?? engineFromSettings(settings);
  const coreStrategies = strategiesPending ?? coreStrategiesFromSettings(settings);

  const refresh = useCallback(async () => {
    setEnginePending(null);
    setStrategiesPending(null);
    setError(null);
    try {
      const s = await getSettings();
      setSettings(s);
      const sym = s.default_symbol?.trim() || 'AAPL';
      const ev = await getStrategyEngineEvaluate(sym).catch(() => null);
      setEvalResult(ev);
    } catch (e) {
      setSettings(null);
      setError(formatApiError(e));
    }
  }, []);

  useFocusRefresh(refresh);
  useRefreshOnAppActive(refresh);

  const pushEngine = useCallback(
    async (partial: NonNullable<SettingsPatch['strategy_engine']>) => {
      setEnginePending((prev) => mergeEnginePatch(prev ?? engineFromSettings(settings), partial));
      setError(null);
      try {
        const next = await patchSettings({ strategy_engine: partial });
        setSettings(next);
        setEnginePending(null);
      } catch (e) {
        setError(formatApiError(e));
        setEnginePending(null);
      }
    },
    [settings],
  );

  const pushStrategies = useCallback(
    async (next: StrategyToggles) => {
      setStrategiesPending(next);
      setError(null);
      try {
        const patched = await patchSettings({ strategies: next });
        setSettings(patched);
        setStrategiesPending(null);
      } catch (e) {
        setError(formatApiError(e));
        setStrategiesPending(null);
      }
    },
    [],
  );

  const toggleStrategy = (key: keyof StrategyEngineConfig['toggles'], value: boolean) => {
    void pushEngine({
      toggles: { ...engine.toggles, [key]: value },
    });
  };

  const runBacktest = async () => {
    setBacktestResult(null);
    setError(null);
    try {
      const r = await postStrategyEngineBacktest({
        symbol: backtestSym.trim() || 'AAPL',
        lookback_days: 14,
      });
      if (r.error) {
        setBacktestResult(`No data: ${r.error}`);
      } else {
        setBacktestResult(
          `Trades ${r.trades ?? 0} · Win rate ${r.win_rate != null ? (r.win_rate * 100).toFixed(1) : '—'}% · PnL proxy ${r.pnl_proxy ?? '—'}`,
        );
      }
    } catch (e) {
      setError(formatApiError(e));
    }
  };

  if (!settings) {
    return (
      <SafeAreaView style={styles.safe}>
        <Text style={styles.title}>Strategies</Text>
        <Text style={styles.sub}>
          {error ?? `Cannot reach API at ${getApiBaseUrl()}`}
        </Text>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <ScrollView
        contentContainerStyle={[styles.scroll, { paddingBottom: scrollBottomPad }]}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        showsHorizontalScrollIndicator={false}>
        <Text style={styles.title}>Strategies</Text>
        <Text style={styles.sub}>
          One place for the main loop: core signals and multi-asset scanner below. Engine modules and
          risk run under that — when engine AI auto-execute is on, it takes the default symbol before
          the scanner.
        </Text>

        {error ? <Text style={styles.err}>{error}</Text> : null}

        <View style={styles.coreScannerWrap}>
          <StrategyToggle strategies={coreStrategies} onChange={(next) => void pushStrategies(next)} />
        </View>

        <Text style={styles.section}>Engine</Text>
        <Text style={styles.hint}>
          Pluggable modules (RSI, MACD, ADX, volume stack). Manual = evaluation only.
        </Text>

        <Text style={styles.section}>Mode</Text>
        <View style={styles.modeRow}>
          <Pressable
            style={[styles.modeChip, engine.mode === 'manual' && styles.modeChipOn]}
            onPress={() => void pushEngine({ mode: 'manual' })}>
            <Text style={[styles.modeChipText, engine.mode === 'manual' && styles.modeChipTextOn]}>
              Manual
            </Text>
          </Pressable>
          <Pressable
            style={[styles.modeChip, engine.mode === 'ai' && styles.modeChipOn]}
            onPress={() => void pushEngine({ mode: 'ai' })}>
            <Text style={[styles.modeChipText, engine.mode === 'ai' && styles.modeChipTextOn]}>
              AI automation
            </Text>
          </Pressable>
        </View>

        <View style={styles.rowBetween}>
          <Text style={styles.label}>Auto-execute (engine)</Text>
          <Switch
            value={engine.auto_execute}
            onValueChange={(v) => void pushEngine({ auto_execute: v })}
            disabled={engine.mode !== 'ai'}
            trackColor={{ false: colors.border, true: colors.inverseBg }}
          />
        </View>
        <Text style={styles.hint}>
          Requires AI mode, auto-trading on, and takes priority over the AI scanner for the default
          symbol.
        </Text>

        <Text style={styles.section}>Engine modules</Text>
        {(Object.keys(engine.toggles) as (keyof StrategyEngineConfig['toggles'])[]).map((k) => (
          <View key={k} style={styles.rowBetween}>
            <Text style={styles.label}>{STRATEGY_LABELS[k] ?? k}</Text>
            <Switch
              value={engine.toggles[k]}
              onValueChange={(v) => toggleStrategy(k, v)}
              trackColor={{ false: colors.border, true: colors.inverseBg }}
            />
          </View>
        ))}

        <View style={styles.rowBetween}>
          <Text style={styles.label}>Liquidity filter (volume / spread proxy)</Text>
          <Switch
            value={engine.enforce_liquidity}
            onValueChange={(v) => void pushEngine({ enforce_liquidity: v })}
            trackColor={{ false: colors.border, true: colors.inverseBg }}
          />
        </View>

        <Text style={styles.section}>Engine risk</Text>
        <View style={styles.sliderBlock}>
          <View style={styles.sliderLabels}>
            <Text style={styles.label}>Max risk per trade</Text>
            <Text style={styles.sliderValue}>
              {(engine.max_risk_per_trade_pct * 100).toFixed(2)}%
            </Text>
          </View>
          <Slider
            minimumValue={0.005}
            maximumValue={0.2}
            value={engine.max_risk_per_trade_pct}
            onSlidingComplete={(v) => void pushEngine({ max_risk_per_trade_pct: v })}
            minimumTrackTintColor={colors.inverseBg}
            maximumTrackTintColor={colors.border}
            thumbTintColor={colors.inverseBg}
          />
        </View>

        <View style={styles.sliderBlock}>
          <View style={styles.sliderLabels}>
            <Text style={styles.label}>Reward : risk</Text>
            <Text style={styles.sliderValue}>{engine.rr_ratio.toFixed(1)}</Text>
          </View>
          <Slider
            minimumValue={1}
            maximumValue={5}
            step={0.5}
            value={engine.rr_ratio}
            onSlidingComplete={(v) => void pushEngine({ rr_ratio: v })}
            minimumTrackTintColor={colors.inverseBg}
            maximumTrackTintColor={colors.border}
            thumbTintColor={colors.inverseBg}
          />
        </View>

        <View style={styles.sliderBlock}>
          <View style={styles.sliderLabels}>
            <Text style={styles.label}>Daily loss limit</Text>
            <Text style={styles.sliderValue}>{engine.daily_loss_limit_pct.toFixed(1)}%</Text>
          </View>
          <Slider
            minimumValue={0.5}
            maximumValue={25}
            value={engine.daily_loss_limit_pct}
            onSlidingComplete={(v) => void pushEngine({ daily_loss_limit_pct: v })}
            minimumTrackTintColor={colors.inverseBg}
            maximumTrackTintColor={colors.border}
            thumbTintColor={colors.inverseBg}
          />
        </View>

        <Text style={styles.section}>Live snapshot ({settings.default_symbol})</Text>
        <Pressable style={styles.refreshBtn} onPress={() => void refresh()}>
          <MaterialIcons name="refresh" size={20} color={colors.text} />
          <Text style={styles.refreshBtnText}>Refresh evaluation</Text>
        </Pressable>
        {evalResult?.consensus ? (
          <View style={styles.snapshotCard}>
            <Text style={styles.snapMain}>
              {evalResult.consensus} · {evalResult.confidence?.toFixed(0) ?? '—'}% conf
            </Text>
            {evalResult.indicators ? (
              <Text style={styles.snapInd}>
                RSI {evalResult.indicators.rsi_14?.toFixed(1) ?? '—'} · ADX{' '}
                {evalResult.indicators.adx?.toFixed(1) ?? '—'} · Vol ratio{' '}
                {evalResult.indicators.volume_ratio?.toFixed(2) ?? '—'}
              </Text>
            ) : null}
            {evalResult.risk && typeof evalResult.risk.suggested_qty === 'number' ? (
              <Text style={styles.snapInd}>
                Suggested qty (risk-sized): {evalResult.risk.suggested_qty.toFixed(4)}
              </Text>
            ) : null}
          </View>
        ) : (
          <Text style={styles.hint}>No evaluation yet.</Text>
        )}

        <Text style={styles.section}>Quick backtest (5m bars)</Text>
        <View style={styles.btRow}>
          <TextInput
            style={styles.input}
            value={backtestSym}
            onChangeText={setBacktestSym}
            autoCapitalize="characters"
            placeholder="Symbol"
            placeholderTextColor={colors.muted}
          />
          <Pressable style={styles.runBtn} onPress={() => void runBacktest()}>
            <Text style={styles.runBtnText}>Run</Text>
          </Pressable>
        </View>
        {backtestResult ? <Text style={styles.backtestOut}>{backtestResult}</Text> : null}
      </ScrollView>
    </SafeAreaView>
  );
}

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.bg },
    scroll: { padding: 16, paddingBottom: 16 },
    title: { fontSize: 22, fontWeight: '700', color: c.text },
    sub: { marginTop: 8, color: c.muted, fontSize: 14, lineHeight: 20 },
    coreScannerWrap: { marginTop: 4 },
    err: { color: '#c62828', marginTop: 8 },
    section: {
      marginTop: 20,
      marginBottom: 8,
      fontSize: 13,
      fontWeight: '700',
      color: c.muted,
      textTransform: 'uppercase',
      letterSpacing: 0.6,
    },
    modeRow: { flexDirection: 'row', gap: 10, marginBottom: 8 },
    modeChip: {
      flex: 1,
      paddingVertical: 12,
      borderRadius: TradingRadii.input,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      alignItems: 'center',
      backgroundColor: c.surface,
    },
    modeChipOn: {
      borderColor: c.inverseBg,
      backgroundColor: c.surface2,
    },
    modeChipText: { fontSize: 15, fontWeight: '600', color: c.muted },
    modeChipTextOn: { color: c.text },
    rowBetween: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingVertical: 4,
      marginTop: 4,
    },
    label: { flex: 1, color: c.text, fontSize: 15, fontWeight: '500' },
    hint: { color: c.muted, fontSize: 12, lineHeight: 17, marginTop: 6 },
    sliderBlock: { marginTop: 8 },
    sliderLabels: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 4 },
    sliderValue: { color: c.text, fontWeight: '700', fontVariant: ['tabular-nums'] },
    refreshBtn: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 8,
      alignSelf: 'flex-start',
      paddingVertical: 8,
    },
    refreshBtnText: { color: c.text, fontWeight: '600' },
    snapshotCard: {
      marginTop: 8,
      padding: 14,
      borderRadius: TradingRadii.card,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      backgroundColor: c.surface,
    },
    snapMain: { fontSize: 17, fontWeight: '700', color: c.text },
    snapInd: { marginTop: 6, color: c.textSecondary, fontSize: 13, lineHeight: 18 },
    btRow: { flexDirection: 'row', gap: 10, alignItems: 'center' },
    input: {
      flex: 1,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      borderRadius: TradingRadii.input,
      paddingHorizontal: 12,
      paddingVertical: 10,
      color: c.text,
      fontSize: 16,
      fontWeight: '600',
    },
    runBtn: {
      paddingHorizontal: 18,
      paddingVertical: 12,
      borderRadius: TradingRadii.input,
      backgroundColor: c.inverseBg,
    },
    runBtnText: { color: c.bg, fontWeight: '700' },
    backtestOut: { marginTop: 8, color: c.textSecondary, fontSize: 14 },
  });
}
