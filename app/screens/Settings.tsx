import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    ActivityIndicator,
    Alert,
    Modal,
    Pressable,
    ScrollView,
    StyleSheet,
    Switch,
    Text,
    TextInput,
    View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { API_SHORT_HINT } from '@/components/api/connectionCopy';
import { ApiErrorPanel } from '@/components/api/ApiErrorPanel';
import { ApiLoadingLayout } from '@/components/api/ApiLoadingLayout';
import { LiveToggle } from '@/components/trading/LiveToggle';
import { RiskSlider } from '@/components/trading/RiskSlider';
import { aiLearningLastRunLines } from '@/lib/ai-learning-format';
import { TRADING_STYLE_DISCLAIMER } from '@/lib/dayTradingPresets';
import {
    formatApiError,
    getAiAssets,
    getApiBaseUrl,
    getSettings,
    invalidateCache,
    patchSettings,
    postSelectedAssets,
    setAutoTrade,
    setLiveMode,
} from '@/lib/api';
import { useFocusRefresh, useRefreshOnAppActive, useStaleRequestGuard } from '@/lib/sync-hooks';
import { useTabScreenBottomPadding } from '@/lib/tab-safe-area';
import { useToast } from '@/lib/toast-context';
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
  const showSaved = useToast();
  const styles = useMemo(() => createSettingsStyles(colors), [colors]);
  const switchTrack = useMemo(
    () => ({ false: colors.border, true: colors.inverseBg }) as const,
    [colors],
  );

  const [data, setData] = useState<AppSettingsResponse | null>(null);
  const [aiAssets, setAiAssets] = useState<AiAssetsResponse | null>(null);
  /** True until the in-flight request finishes (first open or explicit retry). */
  const [connecting, setConnecting] = useState(true);
  const [symbolPickerOpen, setSymbolPickerOpen] = useState(false);
  const [lastRunOpen, setLastRunOpen] = useState(false);
  const [pennyBusy, setPennyBusy] = useState(false);
  const [paperKeyId, setPaperKeyId] = useState('');
  const [paperSecret, setPaperSecret] = useState('');
  const [liveKeyId, setLiveKeyId] = useState('');
  const [liveSecret, setLiveSecret] = useState('');
  const [paperKeyBusy, setPaperKeyBusy] = useState(false);
  const [liveKeyBusy, setLiveKeyBusy] = useState(false);
  const [alpacaKeysExpanded, setAlpacaKeysExpanded] = useState(false);
  const [paperKeysExpanded, setPaperKeysExpanded] = useState(false);
  const [liveKeysExpanded, setLiveKeysExpanded] = useState(false);

  const topSymbols = useMemo(() => topScannerSymbols(aiAssets), [aiAssets]);
  const scrollBottomPad = useTabScreenBottomPadding();
  const staleGuard = useStaleRequestGuard();

  const refresh = useCallback(async () => {
    const isCurrent = staleGuard();
    try {
      // Avoid a TTL cache hit on /settings while ai-assets is still loading — stale settings
      // could overwrite state after PATCH (e.g. day_trading toggle).
      invalidateCache('/settings');
      const [s, assets] = await Promise.all([
        getSettings(),
        getAiAssets().catch(() => null),
      ]);
      if (!isCurrent()) return;
      setData(s);
      setAiAssets(assets);
    } catch {
      if (!isCurrent()) return;
      setData(null);
      setAiAssets(null);
    } finally {
      if (!isCurrent()) return;
      setConnecting(false);
    }
  }, [staleGuard]);

  const retryFetch = useCallback(() => {
    setConnecting(true);
    void refresh();
  }, [refresh]);

  useFocusRefresh(refresh);
  useRefreshOnAppActive(refresh);

  useEffect(() => {
    if (!alpacaKeysExpanded) {
      setPaperKeysExpanded(false);
      setLiveKeysExpanded(false);
    }
  }, [alpacaKeysExpanded]);

  if (connecting) {
    return (
      <ApiLoadingLayout
        title="Settings"
        message="Connecting to server…"
        paddingBottom={scrollBottomPad}
        edges={['top']}
      />
    );
  }

  if (!data) {
    return (
      <ApiErrorPanel
        contextTitle="Settings"
        userMessage={API_SHORT_HINT}
        onRetry={retryFetch}
        apiBaseUrl={getApiBaseUrl()}
        paddingBottom={scrollBottomPad}
        edges={['top']}
      />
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
          <Pressable
            style={({ pressed }) => [styles.alpacaMainHeader, pressed && styles.alpacaMainHeaderPressed]}
            onPress={() => setAlpacaKeysExpanded((o) => !o)}
            accessibilityRole="button"
            accessibilityState={{ expanded: alpacaKeysExpanded }}
            accessibilityLabel="Alpaca API keys, expand or collapse">
            <View style={styles.alpacaMainHeaderText}>
              <Text style={styles.cardTitle}>Alpaca API keys</Text>
              <Text style={styles.alpacaMainSummary} numberOfLines={1}>
                {data.paper_keys_configured === true ? 'Paper ready' : 'Paper needed'}
                {' · '}
                {data.live_eligible ? 'Live ready' : 'Live needed'}
              </Text>
            </View>
            <MaterialIcons
              name={alpacaKeysExpanded ? 'expand-less' : 'expand-more'}
              size={26}
              color={colors.textSecondary}
            />
          </Pressable>

          {alpacaKeysExpanded ? (
            <View style={styles.alpacaExpanded}>
              <Text style={styles.hint}>
                Stored on your Fiboflow server (Supabase when migrated). Secrets are not shown again after
                save. You can also use ALPACA_* in server/.env.
              </Text>

              <View style={styles.keysSubsection}>
                <Pressable
                  style={({ pressed }) => [
                    styles.keysSubHeader,
                    pressed && styles.keysSubHeaderPressed,
                  ]}
                  onPress={() => setPaperKeysExpanded((o) => !o)}
                  accessibilityRole="button"
                  accessibilityState={{ expanded: paperKeysExpanded }}
                  accessibilityLabel="Paper trading keys">
                  <View style={styles.keysSubHeaderText}>
                    <Text style={styles.keysSubTitle}>Paper</Text>
                    <Text
                      style={[
                        styles.keysSubBadge,
                        data.paper_keys_configured === true ? styles.keyStatusOk : styles.keyStatusWarn,
                      ]}>
                      {data.paper_keys_configured === true ? 'Connected' : 'Not set'}
                    </Text>
                  </View>
                  <MaterialIcons
                    name={paperKeysExpanded ? 'expand-less' : 'expand-more'}
                    size={22}
                    color={colors.muted}
                  />
                </Pressable>
                {paperKeysExpanded ? (
                  <View style={styles.keysSubBody}>
                    <Text style={styles.fieldLabel}>Key ID</Text>
                    <View style={styles.secretInputWrap}>
                      <TextInput
                        style={styles.secretInput}
                        value={paperKeyId}
                        onChangeText={setPaperKeyId}
                        autoCapitalize="none"
                        autoCorrect={false}
                        editable={!paperKeyBusy}
                        placeholder="PK…"
                        placeholderTextColor={colors.mutedLight}
                      />
                    </View>
                    <Text style={styles.fieldLabel}>Secret</Text>
                    <View style={styles.secretInputWrap}>
                      <TextInput
                        style={styles.secretInput}
                        value={paperSecret}
                        onChangeText={setPaperSecret}
                        autoCapitalize="none"
                        autoCorrect={false}
                        editable={!paperKeyBusy}
                        secureTextEntry
                        placeholder="••••••••"
                        placeholderTextColor={colors.mutedLight}
                      />
                    </View>
                    <Pressable
                      disabled={paperKeyBusy}
                      onPress={() => {
                        const k = paperKeyId.trim();
                        const s = paperSecret.trim();
                        if (!k && !s) {
                          Alert.alert(
                            'Clear paper keys?',
                            'Remove paper credentials from the server. Env vars still apply on restart unless overridden in the database.',
                            [
                              { text: 'Cancel', style: 'cancel' },
                              {
                                text: 'Clear',
                                style: 'destructive',
                                onPress: () => {
                                  void (async () => {
                                    setPaperKeyBusy(true);
                                    try {
                                      const next = await patchSettings({
                                        alpaca_paper_key: '',
                                        alpaca_paper_secret: '',
                                      });
                                      setData(next);
                                      setPaperKeyId('');
                                      setPaperSecret('');
                                      invalidateCache('/account');
                                      invalidateCache('/positions');
                                      invalidateCache('/portfolio/history');
                                      showSaved('Paper keys cleared');
                                    } catch (e) {
                                      Alert.alert('Paper keys', formatApiError(e));
                                    } finally {
                                      setPaperKeyBusy(false);
                                    }
                                  })();
                                },
                              },
                            ],
                          );
                          return;
                        }
                        if (!k || !s) {
                          Alert.alert(
                            'Paper keys',
                            'Enter both Key ID and Secret, or leave both empty and tap Save to clear stored paper keys.',
                          );
                          return;
                        }
                        void (async () => {
                          setPaperKeyBusy(true);
                          try {
                            const next = await patchSettings({
                              alpaca_paper_key: k,
                              alpaca_paper_secret: s,
                            });
                            setData(next);
                            setPaperKeyId('');
                            setPaperSecret('');
                            invalidateCache('/account');
                            invalidateCache('/positions');
                            invalidateCache('/portfolio/history');
                            showSaved('Paper keys saved');
                          } catch (e) {
                            Alert.alert('Paper keys', formatApiError(e));
                          } finally {
                            setPaperKeyBusy(false);
                          }
                        })();
                      }}
                      style={({ pressed }) => [
                        styles.keysPrimaryBtn,
                        styles.keysPrimaryBtnSpaced,
                        paperKeyBusy && styles.keysBtnDisabled,
                        pressed && !paperKeyBusy && styles.keysBtnPressed,
                      ]}>
                      {paperKeyBusy ? (
                        <ActivityIndicator color={colors.inverseText} />
                      ) : (
                        <Text style={styles.keysPrimaryBtnText}>Save paper keys</Text>
                      )}
                    </Pressable>
                  </View>
                ) : null}
              </View>

              <View style={[styles.keysSubsection, styles.keysSubsectionDivider]}>
                <Pressable
                  style={({ pressed }) => [
                    styles.keysSubHeader,
                    pressed && styles.keysSubHeaderPressed,
                  ]}
                  onPress={() => setLiveKeysExpanded((o) => !o)}
                  accessibilityRole="button"
                  accessibilityState={{ expanded: liveKeysExpanded }}
                  accessibilityLabel="Live trading keys">
                  <View style={styles.keysSubHeaderText}>
                    <Text style={styles.keysSubTitle}>Live</Text>
                    <Text
                      style={[
                        styles.keysSubBadge,
                        data.live_eligible ? styles.keyStatusOk : styles.keyStatusWarn,
                      ]}>
                      {data.live_eligible ? 'Connected' : 'Not set'}
                    </Text>
                  </View>
                  <MaterialIcons
                    name={liveKeysExpanded ? 'expand-less' : 'expand-more'}
                    size={22}
                    color={colors.muted}
                  />
                </Pressable>
                {liveKeysExpanded ? (
                  <View style={styles.keysSubBody}>
                    <Text style={styles.fieldLabel}>Key ID</Text>
                    <View style={styles.secretInputWrap}>
                      <TextInput
                        style={styles.secretInput}
                        value={liveKeyId}
                        onChangeText={setLiveKeyId}
                        autoCapitalize="none"
                        autoCorrect={false}
                        editable={!liveKeyBusy}
                        placeholder="AK…"
                        placeholderTextColor={colors.mutedLight}
                      />
                    </View>
                    <Text style={styles.fieldLabel}>Secret</Text>
                    <View style={styles.secretInputWrap}>
                      <TextInput
                        style={styles.secretInput}
                        value={liveSecret}
                        onChangeText={setLiveSecret}
                        autoCapitalize="none"
                        autoCorrect={false}
                        editable={!liveKeyBusy}
                        secureTextEntry
                        placeholder="••••••••"
                        placeholderTextColor={colors.mutedLight}
                      />
                    </View>
                    <Pressable
                      disabled={liveKeyBusy}
                      onPress={() => {
                        const k = liveKeyId.trim();
                        const s = liveSecret.trim();
                        if (!k && !s) {
                          Alert.alert(
                            'Clear live keys?',
                            'Remove live credentials from the server. You will not be able to enable live mode until keys are set again.',
                            [
                              { text: 'Cancel', style: 'cancel' },
                              {
                                text: 'Clear',
                                style: 'destructive',
                                onPress: () => {
                                  void (async () => {
                                    setLiveKeyBusy(true);
                                    try {
                                      const next = await patchSettings({
                                        alpaca_live_key: '',
                                        alpaca_live_secret: '',
                                      });
                                      setData(next);
                                      setLiveKeyId('');
                                      setLiveSecret('');
                                      invalidateCache('/account');
                                      invalidateCache('/positions');
                                      invalidateCache('/portfolio/history');
                                      showSaved('Live keys cleared');
                                    } catch (e) {
                                      Alert.alert('Live keys', formatApiError(e));
                                    } finally {
                                      setLiveKeyBusy(false);
                                    }
                                  })();
                                },
                              },
                            ],
                          );
                          return;
                        }
                        if (!k || !s) {
                          Alert.alert(
                            'Live keys',
                            'Enter both Key ID and Secret, or leave both empty and tap Save to clear stored live keys.',
                          );
                          return;
                        }
                        void (async () => {
                          setLiveKeyBusy(true);
                          try {
                            const next = await patchSettings({
                              alpaca_live_key: k,
                              alpaca_live_secret: s,
                            });
                            setData(next);
                            setLiveKeyId('');
                            setLiveSecret('');
                            invalidateCache('/account');
                            invalidateCache('/positions');
                            invalidateCache('/portfolio/history');
                            showSaved('Live keys saved');
                          } catch (e) {
                            Alert.alert('Live keys', formatApiError(e));
                          } finally {
                            setLiveKeyBusy(false);
                          }
                        })();
                      }}
                      style={({ pressed }) => [
                        styles.keysPrimaryBtn,
                        styles.keysPrimaryBtnSpaced,
                        liveKeyBusy && styles.keysBtnDisabled,
                        pressed && !liveKeyBusy && styles.keysBtnPressed,
                      ]}>
                      {liveKeyBusy ? (
                        <ActivityIndicator color={colors.inverseText} />
                      ) : (
                        <Text style={styles.keysPrimaryBtnText}>Save live keys</Text>
                      )}
                    </Pressable>
                  </View>
                ) : null}
              </View>
            </View>
          ) : null}
        </View>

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
                  showSaved('Saved');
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
              showSaved('Saved');
            } catch (e) {
              Alert.alert('Error', formatApiError(e));
            }
          }}
        />

        <View style={styles.card}>
          <View style={styles.row}>
            <View style={{ flex: 1 }}>
              <Text style={styles.cardTitle}>Day trading preset</Text>
              <Text style={styles.hint}>
                On: intraday-style caps (shorter max position hold, fewer concurrent names, tighter
                gates). Off: swing-style defaults (max hold timer off, looser caps).
              </Text>
              <Text style={styles.hint}>{TRADING_STYLE_DISCLAIMER}</Text>
            </View>
            <Switch
              value={data.day_trading === true}
              onValueChange={async (v) => {
                try {
                  setData((prev) => (prev ? { ...prev, day_trading: v } : prev));
                  const next = await patchSettings({ day_trading: v });
                  setData((prev) =>
                    prev ? { ...prev, ...next, day_trading: next.day_trading ?? v } : null,
                  );
                  showSaved('Saved');
                } catch (e) {
                  Alert.alert('Error', formatApiError(e));
                  void refresh();
                }
              }}
              trackColor={switchTrack}
              thumbColor={colors.bg}
              ios_backgroundColor={colors.border}
            />
          </View>
        </View>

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
                  showSaved('Saved');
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
                  showSaved('Saved');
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
                  showSaved('Saved');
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
                        showSaved('Saved');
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
                showSaved(live ? 'Live mode enabled' : 'Paper mode');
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
    splashWrap: { flex: 1, paddingHorizontal: 20, paddingTop: 8 },
    splashCenter: {
      flex: 1,
      justifyContent: 'center',
      alignItems: 'center',
      paddingVertical: 32,
    },
    loadingCaption: {
      marginTop: 20,
      fontSize: 15,
      color: c.muted,
      textAlign: 'center',
    },
    retryBtn: {
      alignSelf: 'flex-start',
      marginTop: 16,
      paddingVertical: 12,
      paddingHorizontal: 18,
      borderRadius: TradingRadii.input,
      backgroundColor: c.surface,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
    },
    retryBtnPressed: { opacity: 0.75 },
    retryBtnText: { color: c.text, fontSize: 16, fontWeight: '600' },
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
    alpacaMainHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: 10,
    },
    alpacaMainHeaderPressed: { opacity: 0.72 },
    alpacaMainHeaderText: { flex: 1, minWidth: 0 },
    alpacaMainSummary: {
      color: c.muted,
      fontSize: 13,
      marginTop: 5,
      lineHeight: 18,
    },
    alpacaExpanded: {
      marginTop: 14,
      paddingTop: 14,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: c.borderHairline,
      gap: 2,
    },
    keysSubsection: {
      borderRadius: TradingRadii.input,
      overflow: 'hidden',
    },
    keysSubsectionDivider: {
      marginTop: 8,
      paddingTop: 8,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: c.borderHairline,
    },
    keysSubHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingVertical: 11,
      paddingHorizontal: 2,
      gap: 10,
    },
    keysSubHeaderPressed: { opacity: 0.72 },
    keysSubHeaderText: {
      flex: 1,
      flexDirection: 'row',
      alignItems: 'center',
      flexWrap: 'wrap',
      gap: 10,
      minWidth: 0,
    },
    keysSubTitle: { color: c.text, fontSize: 15, fontWeight: '700' },
    keysSubBadge: { fontSize: 12, fontWeight: '700' },
    keysSubBody: { paddingBottom: 4 },
    fieldLabel: {
      color: c.textSecondary,
      fontSize: 13,
      fontWeight: '600',
      marginTop: 10,
    },
    secretInputWrap: {
      marginTop: 6,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      borderRadius: TradingRadii.input,
      backgroundColor: c.bg,
      paddingHorizontal: 12,
    },
    secretInput: {
      paddingVertical: 11,
      color: c.text,
      fontSize: 16,
    },
    keysPrimaryBtn: {
      backgroundColor: c.inverseBg,
      paddingVertical: 12,
      borderRadius: TradingRadii.pill,
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: 44,
    },
    keysPrimaryBtnSpaced: { marginTop: 14 },
    keysPrimaryBtnText: { color: c.inverseText, fontWeight: '700', fontSize: 14 },
    keysBtnDisabled: { opacity: 0.55 },
    keysBtnPressed: { opacity: 0.85 },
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
