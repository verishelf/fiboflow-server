import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import React, { useCallback, useMemo, useState } from 'react';
import {
    Alert,
    Modal,
    Pressable,
    ScrollView,
    StyleSheet,
    Switch,
    Text,
    View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { LiveToggle } from '@/components/trading/LiveToggle';
import { RiskSlider } from '@/components/trading/RiskSlider';
import { aiLearningLastRunLines } from '@/lib/ai-learning-format';
import {
    formatApiError,
    getAiAssets,
    getApiBaseUrl,
    getSettings,
    patchSettings,
    postSelectedAssets,
    setAutoTrade,
    setLiveMode,
} from '@/lib/api';
import { useFocusRefresh, useRefreshOnAppActive } from '@/lib/sync-hooks';
import { useTabScreenBottomPadding } from '@/lib/tab-safe-area';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { AiAssetsResponse, AppSettingsResponse } from '@/lib/types';

function topScannerSymbols(resp: AiAssetsResponse | null | undefined): string[] {
  if (!resp?.assets?.length) return [];
  const n = Math.max(1, resp.top_n ?? 3);
  const ranked = resp.assets
    .filter((a) => typeof a.rank === 'number' && (a.rank as number) >= 1 && (a.rank as number) <= n)
    .sort((a, b) => (a.rank as number) - (b.rank as number));
  const out: string[] = [];
  const seen = new Set<string>();
  for (const row of ranked) {
    const sym = (row.symbol ?? '').trim().toUpperCase();
    if (!sym || seen.has(sym)) continue;
    seen.add(sym);
    out.push(sym);
  }
  return out;
}

export default function SettingsScreen() {
  const { colors, isDark, setDarkMode } = useTradingTheme();
  const styles = useMemo(() => createSettingsStyles(colors), [colors]);
  const switchTrack = useMemo(
    () => ({ false: colors.border, true: colors.inverseBg }) as const,
    [colors],
  );

  const [data, setData] = useState<AppSettingsResponse | null>(null);
  const [aiAssets, setAiAssets] = useState<AiAssetsResponse | null>(null);
  const [symbolPickerOpen, setSymbolPickerOpen] = useState(false);
  const [lastRunOpen, setLastRunOpen] = useState(false);
  const [pennyBusy, setPennyBusy] = useState(false);

  const topSymbols = useMemo(() => topScannerSymbols(aiAssets), [aiAssets]);
  const scrollBottomPad = useTabScreenBottomPadding();

  const refresh = useCallback(async () => {
    try {
      const [s, assets] = await Promise.all([
        getSettings(),
        getAiAssets().catch(() => null),
      ]);
      setData(s);
      setAiAssets(assets);
    } catch {
      setData(null);
      setAiAssets(null);
    }
  }, []);

  useFocusRefresh(refresh);
  useRefreshOnAppActive(refresh);

  if (!data) {
    return (
      <SafeAreaView style={styles.safe}>
        <Text style={styles.title}>Settings</Text>
        <Text style={styles.sub}>Cannot reach API at {getApiBaseUrl()}</Text>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <ScrollView
        showsVerticalScrollIndicator={false}
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.content}>
        <Text style={styles.title}>Settings</Text>
        <Text style={styles.api}>{getApiBaseUrl()}</Text>

        <View style={styles.card}>
          <View style={styles.row}>
            <View style={{ flex: 1 }}>
              <Text style={styles.cardTitle}>Appearance</Text>
              <Text style={styles.hint}>Dark mode (saved on this device)</Text>
            </View>
            <Switch
              value={isDark}
              onValueChange={setDarkMode}
              trackColor={switchTrack}
              thumbColor={colors.bg}
              ios_backgroundColor={colors.border}
            />
          </View>
        </View>

        <View style={styles.card}>
          <View style={styles.row}>
            <View style={{ flex: 1 }}>
              <Text style={styles.cardTitle}>Auto trading</Text>
              <Text style={styles.hint}>Runs server loop when enabled</Text>
            </View>
            <Switch
              value={data.auto_trade}
              onValueChange={async (v) => {
                try {
                  const next = await setAutoTrade({ enabled: v });
                  setData(next);
                } catch (e) {
                  Alert.alert('Error', formatApiError(e));
                }
              }}
              trackColor={switchTrack}
              thumbColor={colors.bg}
              ios_backgroundColor={colors.border}
            />
          </View>
        </View>

        <RiskSlider
          value={data.risk_pct}
          onChange={async (v) => {
            try {
              const next = await patchSettings({ risk_pct: v });
              setData(next);
            } catch (e) {
              Alert.alert('Error', formatApiError(e));
            }
          }}
        />

        <View style={styles.card}>
          <View style={styles.row}>
            <View style={{ flex: 1 }}>
              <Text style={styles.cardTitle}>AI learning</Text>
              <Text style={styles.hint}>Adjusts scoring from past trades (server)</Text>
              <Text
                style={[
                  styles.hint,
                  styles.keyStatus,
                  data.ai_learning == null
                    ? styles.keyStatusUnknown
                    : data.ai_learning.openai_configured
                      ? styles.keyStatusOk
                      : styles.keyStatusWarn,
                ]}>
                OpenAI key:{' '}
                {data.ai_learning == null
                  ? 'unknown'
                  : data.ai_learning.openai_configured
                    ? 'set'
                    : 'missing'}
              </Text>
            </View>
            <Switch
              value={!!data.ai_learning_enabled}
              onValueChange={async (v) => {
                try {
                  const next = await patchSettings({ ai_learning_enabled: v });
                  setData(next);
                } catch (e) {
                  Alert.alert('Error', formatApiError(e));
                }
              }}
              trackColor={switchTrack}
              thumbColor={colors.bg}
              ios_backgroundColor={colors.border}
            />
          </View>
          {data.ai_learning?.last_suggestion && (
            <View style={styles.lastRun}>
              <Pressable
                style={({ pressed }) => [styles.lastRunHeader, pressed && styles.lastRunHeaderPressed]}
                onPress={() => setLastRunOpen((o) => !o)}
                accessibilityRole="button"
                accessibilityState={{ expanded: lastRunOpen }}
                accessibilityLabel="Last run details">
                <Text style={styles.lastRunTitle}>Last run</Text>
                <MaterialIcons
                  name={lastRunOpen ? 'expand-less' : 'expand-more'}
                  size={22}
                  color={colors.textSecondary}
                />
              </Pressable>
              {lastRunOpen
                ? aiLearningLastRunLines(data.ai_learning.last_suggestion).map((line, i) => (
                    <Text key={i} style={styles.lastRunLine}>
                      {line}
                    </Text>
                  ))
                : null}
            </View>
          )}
        </View>

        <View style={styles.card}>
          <Text style={styles.cardTitle}>Trading strategies</Text>
          <Text style={styles.hint}>
            Standard, Fibonacci, hybrid, and multi-asset AI scanner are configured on the Strategies
            tab so the main trading stack lives in one place.
          </Text>
        </View>

        <View style={styles.card}>
          <View style={styles.row}>
            <View style={{ flex: 1 }}>
              <Text style={styles.cardTitle}>Penny stock mode</Text>
              <Text style={styles.hint}>
                When on, the AI scanner and auto-trader only use the daily penny watchlist
                ($0.30–$5.00, NYSE/NASDAQ, volume and momentum filters). Run a scan on the server
                (POST /penny-watchlist/scan or scheduled job) so the list is not empty — otherwise
                new auto-trades are blocked while this mode is enabled.
              </Text>
            </View>
            <Switch
              value={data.ai_asset_selection?.penny_stock_mode === true}
              disabled={pennyBusy}
              onValueChange={async (v) => {
                const sel = data.ai_asset_selection;
                setPennyBusy(true);
                try {
                  const next = await postSelectedAssets({
                    selected_symbols: sel?.selected_symbols ?? [],
                    auto_trade_by_symbol: sel?.auto_trade_by_symbol ?? {},
                    penny_stock_mode: v,
                  });
                  setData(next);
                } catch (e) {
                  Alert.alert('Penny stock mode', formatApiError(e));
                } finally {
                  setPennyBusy(false);
                }
              }}
              trackColor={switchTrack}
              thumbColor={colors.bg}
              ios_backgroundColor={colors.border}
            />
          </View>
        </View>

        <View style={styles.card}>
          <Text style={styles.cardTitle}>Default symbol</Text>
          <Text style={styles.hint}>
            With &quot;Follow AI top confidence&quot; on, the server moves the default to whichever scanner name has the
            highest confidence each cycle (chart and non-scanner logic follow that symbol). Pick a symbol below to stay
            on it and turn auto-follow off.
          </Text>
          <View style={styles.followAiRow}>
            <View style={styles.followAiTextWrap}>
              <Text style={styles.followAiLabel}>Follow AI top confidence</Text>
              <Text style={styles.hint}>
                Auto-switch default to the #1 confidence name from the latest scan.
              </Text>
            </View>
            <Switch
              value={data.auto_follow_ai_top_symbol !== false}
              onValueChange={async (v) => {
                try {
                  const next = await patchSettings({ auto_follow_ai_top_symbol: v });
                  setData(next);
                } catch (e) {
                  Alert.alert('Settings', formatApiError(e));
                }
              }}
              trackColor={switchTrack}
              thumbColor={colors.bg}
              ios_backgroundColor={colors.border}
            />
          </View>
          <Text style={styles.hint}>
            Or choose manually from the top {Math.max(1, aiAssets?.top_n ?? 3)} ranked on the Assets tab:
          </Text>
          {topSymbols.length === 0 ? (
            <Text style={[styles.hint, styles.symbolPickerEmpty]}>
              No ranked picks yet. Open the Assets tab or wait for the server scan, then pull to refresh.
            </Text>
          ) : null}
          <Pressable
            style={({ pressed }) => [
              styles.symbolPickerTrigger,
              topSymbols.length === 0 && styles.symbolPickerTriggerDisabled,
              pressed && topSymbols.length > 0 && styles.symbolPickerTriggerPressed,
            ]}
            onPress={() => topSymbols.length > 0 && setSymbolPickerOpen(true)}
            disabled={topSymbols.length === 0}
            accessibilityRole="button"
            accessibilityLabel="Choose default symbol">
            <Text style={styles.symbolPickerValue} numberOfLines={1}>
              {(data.default_symbol ?? '').toUpperCase()}
            </Text>
            <Text style={styles.symbolPickerCaret}>▾</Text>
          </Pressable>
          <Modal
            visible={symbolPickerOpen}
            transparent
            animationType="fade"
            onRequestClose={() => setSymbolPickerOpen(false)}>
            <View style={styles.symbolModalRoot}>
              <Pressable style={styles.symbolModalBackdrop} onPress={() => setSymbolPickerOpen(false)} />
              <View style={styles.symbolModalSheet}>
                {topSymbols.map((sym, i) => (
                  <Pressable
                    key={sym}
                    style={[
                      styles.symbolModalRow,
                      i > 0 && styles.symbolModalRowBorder,
                      (data.default_symbol ?? '').toUpperCase() === sym && styles.symbolModalRowActive,
                    ]}
                    onPress={async () => {
                      setSymbolPickerOpen(false);
                      if ((data.default_symbol ?? '').toUpperCase() === sym) return;
                      try {
                        const next = await patchSettings({ default_symbol: sym });
                        setData(next);
                      } catch (e) {
                        Alert.alert('Error', formatApiError(e));
                      }
                    }}>
                    <Text
                      style={[
                        styles.symbolModalRowText,
                        (data.default_symbol ?? '').toUpperCase() === sym && styles.symbolModalRowTextActive,
                      ]}>
                      #{i + 1} {sym}
                    </Text>
                  </Pressable>
                ))}
              </View>
            </View>
          </Modal>
        </View>

        <View style={{ marginTop: 8 }}>
          <LiveToggle
            value={data.paper_or_live === 'live'}
            eligible={data.live_eligible}
            minWinRate={data.live_threshold.min_win_rate}
            maxDrawdown={data.live_threshold.max_drawdown}
            onChange={async (live) => {
              try {
                const next = await setLiveMode({ enabled: live });
                setData(next);
              } catch (e: unknown) {
                Alert.alert('Live trading', formatApiError(e));
              }
            }}
          />
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

function createSettingsStyles(c: TradingPalette) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.bg },
    content: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 12, gap: 12 },
    title: {
      color: c.text,
      fontSize: 34,
      fontWeight: '700',
      letterSpacing: -0.8,
    },
    sub: { color: c.muted, marginTop: 8, fontSize: 15 },
    api: { color: c.mutedLight, fontSize: 12, marginBottom: 8 },
    card: {
      backgroundColor: c.surface,
      borderRadius: TradingRadii.card,
      padding: 18,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
    },
    cardTitle: { color: c.text, fontSize: 16, fontWeight: '600' },
    hint: { color: c.muted, fontSize: 14, marginTop: 4 },
    keyStatus: { fontSize: 13, marginTop: 6 },
    keyStatusOk: { color: c.profit },
    keyStatusWarn: { color: c.warning },
    keyStatusUnknown: { color: c.mutedLight },
    lastRun: { marginTop: 12 },
    lastRunHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingVertical: 4,
      marginBottom: 0,
    },
    lastRunHeaderPressed: { opacity: 0.65 },
    lastRunTitle: { color: c.text, fontSize: 16, fontWeight: '600' },
    lastRunLine: {
      color: c.textSecondary,
      fontSize: 14,
      lineHeight: 21,
      marginTop: 8,
    },
    row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
    followAiRow: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      justifyContent: 'space-between',
      gap: 12,
      marginTop: 14,
      paddingTop: 14,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: c.border,
    },
    followAiTextWrap: { flex: 1, minWidth: 0 },
    followAiLabel: { color: c.text, fontSize: 15, fontWeight: '700', marginBottom: 4 },
    symbolPickerEmpty: {
      marginTop: 8,
      color: c.mutedLight,
    },
    symbolPickerTrigger: {
      marginTop: 12,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: 10,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      borderRadius: TradingRadii.input,
      paddingHorizontal: 14,
      paddingVertical: 12,
      backgroundColor: c.bg,
    },
    symbolPickerTriggerDisabled: { opacity: 0.55 },
    symbolPickerTriggerPressed: { opacity: 0.75 },
    symbolPickerValue: {
      flex: 1,
      fontSize: 16,
      fontWeight: '600',
      color: c.text,
    },
    symbolPickerCaret: { color: c.muted, fontSize: 12 },
    symbolModalRoot: {
      flex: 1,
      justifyContent: 'center',
      alignItems: 'center',
    },
    symbolModalBackdrop: {
      ...StyleSheet.absoluteFillObject,
      backgroundColor: 'rgba(0,0,0,0.22)',
    },
    symbolModalSheet: {
      minWidth: 200,
      borderRadius: 10,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      backgroundColor: c.surface,
      overflow: 'hidden',
    },
    symbolModalRow: {
      paddingHorizontal: 16,
      paddingVertical: 13,
    },
    symbolModalRowBorder: {
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: c.borderHairline,
    },
    symbolModalRowActive: { backgroundColor: c.surface2 },
    symbolModalRowText: {
      fontSize: 16,
      fontWeight: '600',
      color: c.textSecondary,
      textAlign: 'center',
    },
    symbolModalRowTextActive: { color: c.text },
  });
}
