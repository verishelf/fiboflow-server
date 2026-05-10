import type { TradeDecisionPayload } from '@/lib/types';

/**
 * Shared between TradeCard and TradeDetailModal.
 *
 * The server's `trade_attribution.build_decision` writes a structured payload
 * with `entry_reason` / `exit_reason`, but a lot of historical rows only have
 * the legacy `source` field. `decisionAsPayload` upgrades both to a single
 * shape so the UI can render structured chips for everything.
 */

export const ENTRY_REASON_LABELS = {
  ai_scanner: 'AI Scanner',
  strategy_engine: 'Strategy Engine',
  classic_hybrid: 'Classic Hybrid',
  classic_standard: 'Classic MA+RSI',
  classic_fibonacci: 'Classic Fib',
  manual_bracket: 'Manual Bracket',
  manual_market: 'Manual',
} as const;

export const EXIT_REASON_LABELS = {
  counter_signal: 'Counter signal',
  trail_stop: 'Trailing stop',
  time_stop: 'Max hold',
  kill_switch: 'Kill switch',
  bracket_tp: 'Take profit',
  bracket_sl: 'Stop loss',
  manual: 'Manual',
  scanner_signal: 'Scanner sell',
  submit_error: 'Submit error',
} as const;

const LEGACY_EXIT_MAP: Record<string, string> = {
  trailing_stop: 'trail_stop',
  trail_stop: 'trail_stop',
  time_stop: 'time_stop',
  kill_switch: 'kill_switch',
  counter_signal: 'counter_signal',
  manual: 'manual',
  scanner_signal: 'scanner_signal',
  bracket_tp: 'bracket_tp',
  bracket_sl: 'bracket_sl',
};

const ENTRY_KEYS = new Set(Object.keys(ENTRY_REASON_LABELS));

export function decisionAsPayload(
  raw: TradeDecisionPayload | Record<string, unknown> | null | undefined,
): TradeDecisionPayload | null {
  if (!raw || typeof raw !== 'object') return null;
  const payload: TradeDecisionPayload = { ...(raw as TradeDecisionPayload) };

  const src = typeof payload.source === 'string' ? payload.source : '';
  if (!payload.entry_reason && ENTRY_KEYS.has(src)) {
    payload.entry_reason = src;
    if (!payload.side) payload.side = 'BUY';
  }
  if (!payload.exit_reason && src in LEGACY_EXIT_MAP) {
    payload.exit_reason = LEGACY_EXIT_MAP[src];
    if (!payload.side) payload.side = 'SELL';
  }
  return payload;
}
