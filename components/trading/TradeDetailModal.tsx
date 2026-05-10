import React, { useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from 'react-native';
import Svg, { Polyline } from 'react-native-svg';

import { formatAppDateTime } from '@/lib/appDateTime';
import { getBars } from '@/lib/api';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { TradeDecisionPayload, TradeRow } from '@/lib/types';

import { decisionAsPayload, ENTRY_REASON_LABELS, EXIT_REASON_LABELS } from './tradeDecision';

export interface TradeDetailModalProps {
  trade: TradeRow | null;
  visible: boolean;
  onClose: () => void;
}

function num(v: number | string | null | undefined): number | null {
  if (v === null || v === undefined) return null;
  const n = typeof v === 'string' ? parseFloat(v) : v;
  return Number.isFinite(n) ? n : null;
}

function pretty(v: unknown): string {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') return Number.isFinite(v) ? v.toString() : '—';
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (typeof v === 'string') return v;
  try {
    return JSON.stringify(v, null, 2);
  } catch {
    return String(v);
  }
}

/** Reserved keys already surfaced as chips/sections — don't repeat in the raw blob. */
const STRUCTURED_KEYS = new Set([
  'side',
  'source',
  'entry_reason',
  'exit_reason',
  'regime',
  'mtf_ok',
  'confidence',
  'ml_prob_up',
  'atr_pct_used',
  'risk_pct_used',
  'submit_error',
  'status',
]);

function MiniChart({
  closes,
  height,
}: {
  closes: number[];
  height: number;
}) {
  const { colors } = useTradingTheme();
  const { width } = useWindowDimensions();
  const w = Math.max(220, Math.min(width - 64, 520));

  const geom = useMemo(() => {
    const v = closes.filter((x) => Number.isFinite(x));
    if (v.length < 2) return null;
    let min = Math.min(...v);
    let max = Math.max(...v);
    const span = max - min;
    if (span < 1e-6) {
      const pad = Math.abs(max) * 1e-4 + 0.01;
      min -= pad;
      max += pad;
    }
    const n = v.length;
    const h = Math.max(40, height - 28);
    const pts = v.map((val, i) => {
      const x = n <= 1 ? w / 2 : (i / Math.max(1, n - 1)) * w;
      const y = 6 + (1 - (val - min) / (max - min)) * h;
      return `${x},${y}`;
    });
    return {
      poly: pts.join(' '),
      first: v[0],
      last: v[v.length - 1],
      changePct: ((v[v.length - 1] - v[0]) / Math.abs(v[0] || 1)) * 100,
    };
  }, [closes, w, height]);

  if (!geom) {
    return (
      <View style={[chartStyles.empty, { width: w, height }]}>
        <Text style={[chartStyles.emptyText, { color: colors.muted }]}>No bars yet</Text>
      </View>
    );
  }
  const tone = geom.changePct >= 0 ? colors.profit : colors.loss;
  return (
    <View style={{ width: w }}>
      <Svg width={w} height={height - 14}>
        <Polyline
          points={geom.poly}
          fill="none"
          stroke={tone}
          strokeWidth={2}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      </Svg>
      <View style={chartStyles.legend}>
        <Text style={[chartStyles.legendText, { color: colors.muted }]}>
          {geom.first.toFixed(geom.first < 1 ? 4 : 2)} → {geom.last.toFixed(geom.last < 1 ? 4 : 2)}
        </Text>
        <Text style={[chartStyles.legendText, { color: tone, fontWeight: '700' }]}>
          {geom.changePct >= 0 ? '+' : ''}
          {geom.changePct.toFixed(2)}%
        </Text>
      </View>
    </View>
  );
}

export function TradeDetailModal({ trade, visible, onClose }: TradeDetailModalProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const [bars, setBars] = useState<number[] | null>(null);
  const [loadingBars, setLoadingBars] = useState(false);

  useEffect(() => {
    if (!visible || !trade?.symbol) {
      setBars(null);
      return;
    }
    let cancelled = false;
    setLoadingBars(true);
    getBars(trade.symbol, { limit: 120, days: 5 })
      .then((res) => {
        if (cancelled) return;
        setBars(Array.isArray(res?.closes) ? res.closes : []);
      })
      .catch(() => {
        if (!cancelled) setBars([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingBars(false);
      });
    return () => {
      cancelled = true;
    };
  }, [trade?.symbol, visible]);

  const decision = useMemo<TradeDecisionPayload | null>(() => {
    if (!trade) return null;
    return decisionAsPayload(trade.decision_json);
  }, [trade]);

  if (!trade) return null;

  const pnl = num(trade.pnl);
  const pnlTone = pnl === null ? colors.muted : pnl >= 0 ? colors.profit : colors.loss;
  const sideUp = (trade.side || '').toUpperCase();
  const entryLabel = decision?.entry_reason
    ? ENTRY_REASON_LABELS[decision.entry_reason as keyof typeof ENTRY_REASON_LABELS] ??
      String(decision.entry_reason)
    : null;
  const exitLabel = decision?.exit_reason
    ? EXIT_REASON_LABELS[decision.exit_reason as keyof typeof EXIT_REASON_LABELS] ??
      String(decision.exit_reason)
    : null;

  const extraEntries = decision
    ? Object.entries(decision).filter(([k]) => !STRUCTURED_KEYS.has(k))
    : [];

  return (
    <Modal visible={visible} animationType="slide" transparent onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose}>
        <Pressable style={styles.sheet} onPress={(e) => e.stopPropagation()}>
          <ScrollView contentContainerStyle={styles.body} showsVerticalScrollIndicator={false}>
            <View style={styles.handle} />
            <View style={styles.headerRow}>
              <View style={{ flex: 1 }}>
                <Text style={styles.symbol}>{trade.symbol}</Text>
                <Text style={styles.subtitle}>
                  {trade.strategy} · {trade.paper_or_live.toUpperCase()}
                </Text>
                {trade.created_at ? (
                  <Text style={styles.date}>{formatAppDateTime(trade.created_at)}</Text>
                ) : null}
              </View>
              <Text style={[styles.sideTag, sideUp === 'BUY' ? styles.buy : styles.sell]}>
                {sideUp || '—'}
              </Text>
            </View>

            <View style={styles.priceRow}>
              <Text style={styles.priceLabel}>
                Qty <Text style={styles.priceValue}>{String(trade.qty ?? '—')}</Text>
              </Text>
              <Text style={styles.priceLabel}>
                @ <Text style={styles.priceValue}>{trade.price != null ? String(trade.price) : '—'}</Text>
              </Text>
              <Text style={[styles.pnl, { color: pnlTone }]}>
                PnL {pnl !== null ? pnl.toFixed(2) : '—'}
              </Text>
            </View>

            <View style={styles.divider} />

            <Text style={styles.section}>Why this trade</Text>
            <View style={styles.chipWrap}>
              {entryLabel ? <Chip label={`Entry: ${entryLabel}`} tone="primary" /> : null}
              {exitLabel ? <Chip label={`Exit: ${exitLabel}`} tone="secondary" /> : null}
              {decision?.regime ? <Chip label={`Regime: ${String(decision.regime)}`} /> : null}
              {decision?.mtf_ok != null ? (
                <Chip label={`MTF ${decision.mtf_ok ? 'OK' : 'FAIL'}`} tone={decision.mtf_ok ? 'good' : 'bad'} />
              ) : null}
              {decision?.confidence != null ? (
                <Chip label={`Conf ${Number(decision.confidence).toFixed(0)}%`} />
              ) : null}
              {decision?.ml_prob_up != null ? (
                <Chip label={`P(up) ${(Number(decision.ml_prob_up) * 100).toFixed(1)}%`} />
              ) : null}
              {decision?.atr_pct_used != null ? (
                <Chip label={`ATR ${(Number(decision.atr_pct_used) * 100).toFixed(2)}%`} />
              ) : null}
              {decision?.risk_pct_used != null ? (
                <Chip label={`Risk ${(Number(decision.risk_pct_used) * 100).toFixed(2)}%`} />
              ) : null}
              {decision?.submit_error ? <Chip label={`Error: ${String(decision.submit_error)}`} tone="bad" /> : null}
              {!decision || (!entryLabel && !exitLabel) ? (
                <Chip label="No structured decision recorded" tone="muted" />
              ) : null}
            </View>

            <View style={styles.divider} />

            <Text style={styles.section}>Trade window</Text>
            {loadingBars ? (
              <ActivityIndicator color={colors.inverseBg} style={{ marginVertical: 12 }} />
            ) : bars && bars.length > 1 ? (
              <MiniChart closes={bars} height={120} />
            ) : (
              <Text style={styles.empty}>No recent bars available for {trade.symbol}.</Text>
            )}

            {extraEntries.length > 0 ? (
              <>
                <View style={styles.divider} />
                <Text style={styles.section}>Raw decision payload</Text>
                <View style={styles.kvBlock}>
                  {extraEntries.map(([k, v]) => (
                    <View key={k} style={styles.kvRow}>
                      <Text style={styles.kvKey}>{k}</Text>
                      <Text style={styles.kvVal} selectable>
                        {pretty(v)}
                      </Text>
                    </View>
                  ))}
                </View>
              </>
            ) : null}

            <Pressable
              onPress={onClose}
              style={({ pressed }) => [
                styles.closeBtn,
                { opacity: pressed ? 0.7 : 1 },
              ]}>
              <Text style={styles.closeBtnText}>Close</Text>
            </Pressable>
          </ScrollView>
        </Pressable>
      </Pressable>
    </Modal>
  );
}

function Chip({
  label,
  tone,
}: {
  label: string;
  tone?: 'primary' | 'secondary' | 'good' | 'bad' | 'muted';
}) {
  const { colors } = useTradingTheme();
  const bg =
    tone === 'good'
      ? colors.surface
      : tone === 'bad'
        ? colors.surface
        : tone === 'primary'
          ? colors.inverseBg
          : tone === 'secondary'
            ? colors.surface2
            : colors.surface;
  const fg =
    tone === 'good'
      ? colors.profit
      : tone === 'bad'
        ? colors.loss
        : tone === 'primary'
          ? colors.inverseText
          : tone === 'muted'
            ? colors.muted
            : colors.text;
  return (
    <View style={[chipStyles.chip, { backgroundColor: bg, borderColor: colors.border }]}>
      <Text style={[chipStyles.chipText, { color: fg }]}>{label}</Text>
    </View>
  );
}

const chipStyles = StyleSheet.create({
  chip: {
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 999,
    borderWidth: StyleSheet.hairlineWidth,
    marginRight: 6,
    marginBottom: 6,
  },
  chipText: {
    fontSize: 12,
    fontWeight: '600',
    letterSpacing: 0.2,
  },
});

const chartStyles = StyleSheet.create({
  empty: { justifyContent: 'center', alignItems: 'center' },
  emptyText: { fontSize: 12 },
  legend: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 4 },
  legendText: { fontSize: 12, fontVariant: ['tabular-nums'] },
});

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    backdrop: {
      flex: 1,
      backgroundColor: 'rgba(0,0,0,0.45)',
      justifyContent: 'flex-end',
    },
    sheet: {
      backgroundColor: c.bg,
      borderTopLeftRadius: 24,
      borderTopRightRadius: 24,
      maxHeight: '92%',
      paddingBottom: 24,
    },
    body: {
      paddingHorizontal: 20,
      paddingTop: 8,
    },
    handle: {
      alignSelf: 'center',
      width: 44,
      height: 4,
      borderRadius: 2,
      backgroundColor: c.border,
      marginBottom: 12,
    },
    headerRow: {
      flexDirection: 'row',
      alignItems: 'flex-start',
    },
    symbol: {
      color: c.text,
      fontSize: 24,
      fontWeight: '700',
      letterSpacing: -0.4,
    },
    subtitle: {
      color: c.muted,
      fontSize: 13,
      marginTop: 2,
      textTransform: 'capitalize',
    },
    date: {
      color: c.mutedLight,
      fontSize: 12,
      marginTop: 2,
    },
    sideTag: {
      paddingHorizontal: 10,
      paddingVertical: 4,
      borderRadius: 6,
      fontSize: 12,
      fontWeight: '700',
      letterSpacing: 0.8,
      overflow: 'hidden',
    },
    buy: { color: c.inverseText, backgroundColor: c.profit },
    sell: { color: c.inverseText, backgroundColor: c.loss },
    priceRow: {
      flexDirection: 'row',
      alignItems: 'center',
      marginTop: 16,
      gap: 16,
    },
    priceLabel: { color: c.muted, fontSize: 13 },
    priceValue: { color: c.text, fontWeight: '600' },
    pnl: { marginLeft: 'auto', fontSize: 16, fontWeight: '700' },
    divider: {
      height: StyleSheet.hairlineWidth,
      backgroundColor: c.border,
      marginVertical: 16,
    },
    section: {
      color: c.text,
      fontSize: 14,
      fontWeight: '700',
      letterSpacing: 0.3,
      textTransform: 'uppercase',
      marginBottom: 8,
    },
    chipWrap: {
      flexDirection: 'row',
      flexWrap: 'wrap',
    },
    empty: {
      color: c.muted,
      fontSize: 13,
      marginVertical: 8,
    },
    kvBlock: {
      backgroundColor: c.surface,
      borderRadius: TradingRadii.card,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      padding: 12,
    },
    kvRow: { marginBottom: 8 },
    kvKey: {
      color: c.muted,
      fontSize: 11,
      fontWeight: '700',
      letterSpacing: 0.5,
      textTransform: 'uppercase',
      marginBottom: 2,
    },
    kvVal: {
      color: c.text,
      fontSize: 12,
      fontFamily: Platform.select({ ios: 'Menlo', default: 'monospace' }),
    },
    closeBtn: {
      marginTop: 24,
      backgroundColor: c.inverseBg,
      borderRadius: TradingRadii.pill,
      paddingVertical: 14,
      alignItems: 'center',
    },
    closeBtnText: {
      color: c.inverseText,
      fontWeight: '700',
      fontSize: 15,
      letterSpacing: 0.4,
    },
  });
}
