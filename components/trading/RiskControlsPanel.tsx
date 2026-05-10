import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import React, { useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { formatApiError, patchSettings } from '@/lib/api';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { AppSettingsResponse, RiskControls } from '@/lib/types';

export interface RiskControlsPanelProps {
  data: AppSettingsResponse;
  onApplied: (next: AppSettingsResponse) => void;
}

type FieldKey = keyof RiskControls;

interface FieldDef {
  key: FieldKey;
  label: string;
  hint: string;
  /** UI scale for display only — multiply server value by this to render. */
  displayScale: number;
  /** Same factor applied in reverse on submit. */
  unit: string;
  step?: number;
  min?: number;
  max?: number;
  precision?: number;
  integer?: boolean;
}

const FIELDS: FieldDef[] = [
  {
    key: 'kill_switch_max_daily_dd',
    label: 'Kill switch — max daily DD',
    hint:
      'Halts new BUYs (across classic, scanner, and strategy engine) when day drawdown vs start equity exceeds this.',
    displayScale: 100,
    unit: '%',
    step: 1,
    min: 0.5,
    max: 50,
    precision: 1,
  },
  {
    key: 'kill_switch_max_loss_streak',
    label: 'Kill switch — max loss streak',
    hint: 'Halts new BUYs when this many consecutive losing trades land in a row.',
    displayScale: 1,
    unit: 'trades',
    step: 1,
    min: 1,
    max: 50,
    integer: true,
  },
  {
    key: 'kill_switch_skip_daily_dd_under_usd',
    label: 'Skip daily-DD under',
    hint:
      'Below this account equity, ignore the daily DD trip so a small balance can keep trading. Streak gate still applies.',
    displayScale: 1,
    unit: 'USD',
    step: 25,
    min: 0,
    max: 100_000,
    precision: 0,
  },
  {
    key: 'max_open_positions',
    label: 'Max open positions',
    hint:
      'Hard cap on simultaneously open positions across every strategy. 0 = unlimited (not recommended live).',
    displayScale: 1,
    unit: 'positions',
    step: 1,
    min: 0,
    max: 100,
    integer: true,
  },
  {
    key: 'max_correlation_bucket_pct',
    label: 'Max bucket exposure',
    hint:
      'Per asset-class bucket (crypto / equity) cap as a fraction of equity. Stops 4 BTC-correlated names from blowing one bucket.',
    displayScale: 100,
    unit: '%',
    step: 5,
    min: 5,
    max: 100,
    precision: 0,
  },
  {
    key: 'max_position_hold_sec',
    label: 'Max position hold',
    hint:
      'Trailing-stop loop force-closes a long after this many seconds even if the trail line never breaks. 0 = disabled.',
    displayScale: 1 / 60,
    unit: 'min',
    step: 15,
    min: 0,
    max: 60 * 24 * 7,
    precision: 0,
  },
  {
    key: 'max_asset_exposure_pct',
    label: 'Max single-asset exposure',
    hint: 'Per-symbol concentration cap. The buy clamp also respects min-notional and buying power.',
    displayScale: 100,
    unit: '%',
    step: 5,
    min: 1,
    max: 100,
    precision: 0,
  },
];

function toDisplay(value: number, def: FieldDef): string {
  const v = value * def.displayScale;
  if (def.integer) return String(Math.round(v));
  if (def.precision != null) return v.toFixed(def.precision);
  return String(v);
}

function fromDisplay(text: string, def: FieldDef): number | null {
  const n = parseFloat(text);
  if (!Number.isFinite(n)) return null;
  return n / def.displayScale;
}

function clampField(v: number, def: FieldDef): number {
  let x = v;
  if (def.min != null) x = Math.max(def.min / def.displayScale, x);
  if (def.max != null) x = Math.min(def.max / def.displayScale, x);
  if (def.integer) x = Math.round(x);
  return x;
}

export function RiskControlsPanel({ data, onApplied }: RiskControlsPanelProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const initial = data.risk_controls;
  const [draft, setDraft] = useState<Record<FieldKey, string>>(() =>
    Object.fromEntries(
      FIELDS.map((f) => [f.key, initial ? toDisplay(initial[f.key], f) : '']),
    ) as Record<FieldKey, string>,
  );
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState(false);

  // Re-sync draft if server-side values change (e.g. another client patched).
  useEffect(() => {
    if (!initial) return;
    setDraft(
      Object.fromEntries(FIELDS.map((f) => [f.key, toDisplay(initial[f.key], f)])) as Record<
        FieldKey,
        string
      >,
    );
  }, [initial]);

  if (!initial) {
    return (
      <View style={styles.card}>
        <Text style={styles.cardTitle}>Risk controls</Text>
        <Text style={styles.hint}>Server has not surfaced risk controls yet — refresh.</Text>
      </View>
    );
  }

  const presetNote =
    data.day_trading === true
      ? 'Trading style is Day preset — numbers below match the server bundle until you edit them.'
      : data.day_trading === false
        ? 'Trading style is Swing preset — numbers below match the server bundle until you edit them.'
        : 'Trading style not set — values follow server env / manual edits. Use Day trading preset above to apply a bundle.';

  const dirtyKeys = FIELDS.filter((f) => {
    const parsed = fromDisplay(draft[f.key], f);
    if (parsed == null) return false;
    return Math.abs(clampField(parsed, f) - initial[f.key]) > 1e-9;
  }).map((f) => f.key);

  const apply = async () => {
    if (busy || dirtyKeys.length === 0) return;
    setBusy(true);
    const patch: Partial<RiskControls> = {};
    for (const f of FIELDS) {
      const parsed = fromDisplay(draft[f.key], f);
      if (parsed == null) continue;
      const clamped = clampField(parsed, f);
      if (Math.abs(clamped - initial[f.key]) > 1e-9) {
        patch[f.key] = clamped;
      }
    }
    try {
      const next = await patchSettings({ risk_controls: patch });
      onApplied(next);
    } catch (e) {
      Alert.alert('Risk controls', formatApiError(e));
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setDraft(
      Object.fromEntries(FIELDS.map((f) => [f.key, toDisplay(initial[f.key], f)])) as Record<
        FieldKey,
        string
      >,
    );
  };

  const collapsedSummary =
    dirtyKeys.length > 0
      ? `${dirtyKeys.length} unsaved change${dirtyKeys.length === 1 ? '' : 's'}`
      : 'Kill switch, portfolio caps, max-hold timer';

  return (
    <View style={styles.card}>
      <Pressable
        onPress={() => setExpanded((e) => !e)}
        style={({ pressed }) => [styles.dropdownHeader, pressed && styles.btnPressed]}
        accessibilityRole="button"
        accessibilityState={{ expanded }}
        accessibilityLabel="Risk controls"
        accessibilityHint={expanded ? 'Collapse risk controls' : 'Expand risk controls'}>
        <View style={styles.dropdownHeaderText}>
          <Text style={styles.cardTitle}>Risk controls</Text>
          {!expanded ? (
            <Text style={styles.collapsedSummary} numberOfLines={2}>
              {collapsedSummary}
            </Text>
          ) : null}
        </View>
        <MaterialIcons
          name={expanded ? 'expand-less' : 'expand-more'}
          size={28}
          color={colors.textSecondary}
          style={styles.dropdownChevron}
        />
      </Pressable>

      {expanded ? (
        <>
          <Text style={styles.hint}>
            Live-tunable. Changes hit the trading loop on the next tick (kill switch, portfolio gate,
            max-hold timer).
          </Text>
          <Text style={styles.hint}>{presetNote}</Text>
          {FIELDS.map((f) => (
            <View key={f.key} style={styles.field}>
              <Text style={styles.fieldLabel}>{f.label}</Text>
              <Text style={styles.fieldHint}>{f.hint}</Text>
              <View style={styles.inputRow}>
                <TextInput
                  style={styles.input}
                  value={draft[f.key]}
                  onChangeText={(t) => setDraft((d) => ({ ...d, [f.key]: t }))}
                  keyboardType="decimal-pad"
                  returnKeyType="done"
                  selectTextOnFocus
                  placeholder={toDisplay(initial[f.key], f)}
                  placeholderTextColor={colors.mutedLight}
                />
                <Text style={styles.unit}>{f.unit}</Text>
              </View>
            </View>
          ))}
          <View style={styles.actionRow}>
            <Pressable
              onPress={reset}
              disabled={busy || dirtyKeys.length === 0}
              style={({ pressed }) => [
                styles.btnSecondary,
                (busy || dirtyKeys.length === 0) && styles.btnDisabled,
                pressed && styles.btnPressed,
              ]}>
              <Text style={styles.btnSecondaryText}>Reset</Text>
            </Pressable>
            <Pressable
              onPress={apply}
              disabled={busy || dirtyKeys.length === 0}
              style={({ pressed }) => [
                styles.btnPrimary,
                (busy || dirtyKeys.length === 0) && styles.btnDisabled,
                pressed && styles.btnPressed,
              ]}>
              {busy ? (
                <ActivityIndicator color={colors.inverseText} />
              ) : (
                <Text style={styles.btnPrimaryText}>
                  {dirtyKeys.length === 0
                    ? 'Saved'
                    : `Apply (${dirtyKeys.length})`}
                </Text>
              )}
            </Pressable>
          </View>
        </>
      ) : null}
    </View>
  );
}

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    card: {
      backgroundColor: c.surface,
      borderRadius: TradingRadii.card,
      padding: 18,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
    },
    cardTitle: { color: c.text, fontSize: 16, fontWeight: '700' },
    dropdownHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: 12,
    },
    dropdownHeaderText: { flex: 1, minWidth: 0 },
    dropdownChevron: { marginTop: 2 },
    collapsedSummary: { color: c.muted, fontSize: 13, marginTop: 4, lineHeight: 18 },
    hint: { color: c.muted, fontSize: 13, marginTop: 4, lineHeight: 18 },
    field: {
      marginTop: 14,
      paddingTop: 14,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: c.borderHairline,
    },
    fieldLabel: { color: c.text, fontSize: 14, fontWeight: '600' },
    fieldHint: { color: c.muted, fontSize: 12, marginTop: 2, lineHeight: 16 },
    inputRow: {
      marginTop: 8,
      flexDirection: 'row',
      alignItems: 'center',
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      borderRadius: TradingRadii.input,
      backgroundColor: c.bg,
      paddingHorizontal: 12,
    },
    input: {
      flex: 1,
      paddingVertical: 10,
      color: c.text,
      fontSize: 16,
      fontVariant: ['tabular-nums'],
    },
    unit: { color: c.muted, fontSize: 13, marginLeft: 8 },
    actionRow: {
      marginTop: 16,
      flexDirection: 'row',
      justifyContent: 'flex-end',
      gap: 10,
    },
    btnPrimary: {
      backgroundColor: c.inverseBg,
      paddingHorizontal: 16,
      paddingVertical: 11,
      borderRadius: TradingRadii.pill,
      minWidth: 120,
      alignItems: 'center',
      justifyContent: 'center',
    },
    btnPrimaryText: { color: c.inverseText, fontWeight: '700', fontSize: 14, letterSpacing: 0.3 },
    btnSecondary: {
      backgroundColor: c.surface,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      paddingHorizontal: 16,
      paddingVertical: 11,
      borderRadius: TradingRadii.pill,
    },
    btnSecondaryText: { color: c.text, fontWeight: '600', fontSize: 14 },
    btnPressed: { opacity: 0.75 },
    btnDisabled: { opacity: 0.5 },
  });
}
