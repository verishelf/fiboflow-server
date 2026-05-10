import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { useRouter } from 'expo-router';
import React, { useCallback, useMemo, useState } from 'react';
import {
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { ApiErrorBody } from '@/components/api/ApiErrorPanel';
import { ApiInlineLoading } from '@/components/api/ApiLoadingLayout';
import { API_SHORT_HINT } from '@/components/api/connectionCopy';
import { formatApiError, getApiBaseUrl, getProfileStats } from '@/lib/api';
import { useFocusRefresh, useRefreshOnAppActive, useStaleRequestGuard } from '@/lib/sync-hooks';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, TradingSpacing, type TradingPalette } from '@/lib/trading-theme';
import type { ProfileStatsResponse } from '@/lib/types';

function fmtMoney(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return '—';
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function signedMoney(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return '—';
  const sign = n >= 0 ? '+' : '−';
  const abs = Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `${sign}$${abs}`;
}

export default function ProfileScreen() {
  const router = useRouter();
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const [data, setData] = useState<ProfileStatsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const staleGuard = useStaleRequestGuard();

  const load = useCallback(async () => {
    const isCurrent = staleGuard();
    setError(null);
    try {
      const s = await getProfileStats();
      if (!isCurrent()) return;
      setData(s);
    } catch (e) {
      if (!isCurrent()) return;
      setData(null);
      setError(formatApiError(e));
    } finally {
      if (!isCurrent()) return;
      setRefreshing(false);
    }
  }, [staleGuard]);

  useFocusRefresh(load);
  useRefreshOnAppActive(load);

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const learn = data?.ai_learning;

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <View style={styles.header}>
        <TouchableOpacity
          onPress={() => router.back()}
          style={styles.backBtn}
          accessibilityRole="button"
          accessibilityLabel="Back">
          <MaterialIcons name="arrow-back" size={24} color={colors.text} />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>Profile</Text>
        <View style={{ width: 40 }} />
      </View>

      {!data && !error ? (
        <ApiInlineLoading message="Loading profile…" showApiUrl />
      ) : error ? (
        <ScrollView
          contentContainerStyle={styles.scroll}
          showsVerticalScrollIndicator={false}
          showsHorizontalScrollIndicator={false}
          refreshControl={
            <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.inverseBg} />
          }>
          <ApiErrorBody
            contextTitle="Profile"
            userMessage={API_SHORT_HINT}
            technicalDetail={error}
            onRetry={() => {
              setRefreshing(true);
              void load();
            }}
            apiBaseUrl={getApiBaseUrl()}
            paddingBottom={0}
          />
        </ScrollView>
      ) : (
        <ScrollView
          contentContainerStyle={styles.scroll}
          refreshControl={
            <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.inverseBg} />
          }
          showsVerticalScrollIndicator={false}
          showsHorizontalScrollIndicator={false}>
          <View style={styles.hero}>
            <View style={[styles.avatar, { borderColor: colors.inverseBg }]}>
              <Text style={styles.avatarText}>F</Text>
            </View>
            <Text style={styles.heroSub}>Fiboflow trader</Text>
            <Text style={styles.modePill}>
              Broker: {(data!.broker_mode ?? '').toUpperCase()}
              {data!.settings_wants_live ? ' · Live requested' : ''}
            </Text>
          </View>

          <Text style={styles.section}>Account</Text>
          <View style={styles.card}>
            <ProfileRow colors={colors} label="Equity" value={`$${fmtMoney(parseFloat(String(data!.account.equity || 0)))}`} />
            <ProfileRow colors={colors} label="Cash" value={`$${fmtMoney(parseFloat(String(data!.account.cash || 0)))}`} />
            <ProfileRow
              colors={colors}
              label="Buying power"
              value={`$${fmtMoney(parseFloat(String(data!.account.buying_power || 0)))}`}
            />
            <ProfileRow colors={colors} label="Status" value={String(data!.account.status ?? '—')} />
          </View>

          <Text style={styles.section}>All-time balance (1Y chart)</Text>
          <View style={styles.card}>
            <ProfileRow
              colors={colors}
              label="Starting equity (range start)"
              value={`$${fmtMoney(data!.all_time_chart.equity_start)}`}
            />
            <ProfileRow
              colors={colors}
              label="Current equity"
              value={`$${fmtMoney(data!.all_time_chart.equity_now)}`}
            />
            <ProfileRow
              colors={colors}
              label="Change"
              value={signedMoney(data!.all_time_chart.change ?? null)}
              valueColor={(data!.all_time_chart.change ?? 0) >= 0 ? colors.profit : colors.loss}
            />
            <ProfileRow
              colors={colors}
              label="Change %"
              value={
                data!.all_time_chart.change_pct != null
                  ? `${data!.all_time_chart.change_pct >= 0 ? '+' : ''}${data!.all_time_chart.change_pct.toFixed(2)}%`
                  : '—'
              }
              valueColor={(data!.all_time_chart.change_pct ?? 0) >= 0 ? colors.profit : colors.loss}
            />
            <Text style={styles.footnote}>
              Starting point is the first Alpaca portfolio-history value in the 1Y window (not bank deposits).
            </Text>
          </View>

          <Text style={styles.section}>Lifetime trades (this broker mode)</Text>
          <View style={styles.card}>
            <ProfileRow colors={colors} label="Trades logged" value={String(data!.trades_lifetime.count)} />
            <ProfileRow
              colors={colors}
              label="Wins / losses (with P/L)"
              value={`${data!.trades_lifetime.wins} / ${data!.trades_lifetime.losses}`}
            />
            <ProfileRow
              colors={colors}
              label="Realized P/L sum"
              value={signedMoney(data!.trades_lifetime.realized_pnl_sum)}
              valueColor={data!.trades_lifetime.realized_pnl_sum >= 0 ? colors.profit : colors.loss}
            />
          </View>

          <Text style={styles.section}>AI learning (dynamic scanner)</Text>
          <View style={styles.card}>
            <ProfileRow colors={colors} label="Learning enabled" value={learn?.enabled ? 'Yes' : 'No'} />
            <ProfileRow colors={colors} label="Runtime active" value={learn?.runtime_active ? 'Yes' : 'No'} />
            <ProfileRow
              colors={colors}
              label="Scanner floor (base → effective)"
              value={`${learn?.base_opportunity_min_confidence ?? '—'} → ${learn?.effective_scanner_min_confidence ?? '—'}`}
            />
            {learn?.max_trades_per_day_from_learning != null ? (
              <ProfileRow
                colors={colors}
                label="Max trades / day (AI)"
                value={String(learn.max_trades_per_day_from_learning)}
              />
            ) : (
              <ProfileRow colors={colors} label="Max trades / day (AI)" value="12 (default)" />
            )}
            <Text style={styles.footnote}>
              OpenAI cycles adjust confidence and daily trade caps. Negative min_confidence_delta lowers the bar when
              the model allows — fewer skipped entries when appropriate.
            </Text>
          </View>

          {data!.performance?.length ? (
            <>
              <Text style={styles.section}>By strategy</Text>
              <View style={styles.card}>
                {data!.performance.map((p) => (
                  <View key={p.strategy} style={styles.perfRow}>
                    <Text style={styles.perfStrat}>{p.strategy}</Text>
                    <Text style={styles.perfMeta}>
                      WR {(p.win_rate * 100).toFixed(0)}% · {p.trades_count} trades · P/L ${fmtMoney(p.total_pnl)}
                    </Text>
                  </View>
                ))}
              </View>
            </>
          ) : null}
        </ScrollView>
      )}
    </SafeAreaView>
  );
}

function ProfileRow({
  colors: c,
  label,
  value,
  valueColor,
}: {
  colors: TradingPalette;
  label: string;
  value: string;
  valueColor?: string;
}) {
  return (
    <View style={profRowStyles.row}>
      <Text style={[profRowStyles.label, { color: c.muted }]}>{label}</Text>
      <Text
        style={[
          profRowStyles.value,
          { color: valueColor ?? c.text },
        ]}>
        {value}
      </Text>
    </View>
  );
}

const profRowStyles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    gap: 12,
    marginVertical: 6,
  },
  label: { fontSize: 14, flex: 1 },
  value: { fontSize: 14, fontWeight: '600', textAlign: 'right', flexShrink: 0, maxWidth: '58%' },
});

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.bg },
    header: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingHorizontal: 8,
      paddingVertical: 8,
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderBottomColor: c.border,
    },
    backBtn: {
      minWidth: TradingSpacing.minTouch,
      minHeight: TradingSpacing.minTouch,
      padding: 8,
      alignItems: 'center',
      justifyContent: 'center',
    },
    headerTitle: { fontSize: 17, fontWeight: '700', color: c.text },
    center: { flex: 1, justifyContent: 'center', alignItems: 'center', gap: 12 },
    muted: { color: c.muted, fontSize: 13 },
    scroll: { padding: 20, paddingBottom: 28 },
    err: { color: c.warning, fontSize: 14, padding: 20 },
    hero: { alignItems: 'center', marginBottom: 24 },
    avatar: {
      width: 88,
      height: 88,
      borderRadius: 44,
      borderWidth: 3,
      alignItems: 'center',
      justifyContent: 'center',
      backgroundColor: c.surface2,
      marginBottom: 10,
    },
    avatarText: { fontSize: 36, fontWeight: '800', color: c.text },
    heroSub: { color: c.muted, fontSize: 15 },
    modePill: {
      marginTop: 10,
      fontSize: 12,
      fontWeight: '600',
      color: c.textSecondary,
      textTransform: 'uppercase',
      letterSpacing: 0.5,
    },
    section: {
      color: c.muted,
      fontSize: 11,
      fontWeight: '700',
      letterSpacing: 1,
      textTransform: 'uppercase',
      marginBottom: 10,
      marginTop: 8,
    },
    card: {
      backgroundColor: c.surface,
      borderRadius: TradingRadii.card,
      padding: 16,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      marginBottom: 16,
    },
    footnote: {
      color: c.mutedLight,
      fontSize: 11,
      lineHeight: 16,
      marginTop: 10,
    },
    perfRow: { marginVertical: 8 },
    perfStrat: { color: c.text, fontWeight: '700', fontSize: 15, textTransform: 'capitalize' },
    perfMeta: { color: c.textSecondary, fontSize: 13, marginTop: 4 },
  });
}
