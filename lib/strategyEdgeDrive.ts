import type { SettingsPatch, StrategyToggles } from '@/lib/types';

const ALL_STRATEGIES_OFF: StrategyToggles = {
  standard: false,
  fibonacci: false,
  hybrid: false,
  ai_scanner: false,
};

/**
 * Map a performance-analytics strategy key (trade history / graph rows) to POST /settings
 * payloads that enable only that path. Sends all four classic toggles so the server does not
 * leave stale keys enabled (PATCH merges only supplied keys).
 *
 * @param autoTrade When true (default), patches include `auto_trade: true`.
 */
export function buildEdgeWinnerSettingsPatch(
  strategyName: string,
  options?: { autoTrade?: boolean },
): SettingsPatch | null {
  const autoTrade = options?.autoTrade !== false;
  const raw = strategyName.trim();
  if (!raw || raw.toLowerCase() === 'unknown') return null;

  const lower = raw.toLowerCase();
  const auto = autoTrade ? ({ auto_trade: true } as const) : {};

  const withClassic = (
    strategies: StrategyToggles,
    strategyEngine: NonNullable<SettingsPatch['strategy_engine']>,
  ): SettingsPatch => ({
    ...auto,
    strategies,
    strategy_engine: strategyEngine,
  });

  if (lower === 'standard') {
    return withClassic(
      { ...ALL_STRATEGIES_OFF, standard: true },
      { mode: 'manual', auto_execute: false },
    );
  }
  if (lower === 'fibonacci') {
    return withClassic(
      { ...ALL_STRATEGIES_OFF, fibonacci: true },
      { mode: 'manual', auto_execute: false },
    );
  }
  if (lower === 'hybrid') {
    return withClassic(
      { ...ALL_STRATEGIES_OFF, hybrid: true },
      { mode: 'manual', auto_execute: false },
    );
  }
  if (lower === 'combined') {
    return withClassic(
      { ...ALL_STRATEGIES_OFF, standard: true, fibonacci: true },
      { mode: 'manual', auto_execute: false },
    );
  }

  if (
    raw === 'AI_SCANNER' ||
    lower === 'ai_scanner' ||
    raw === 'AI_ML_HYBRID' ||
    lower === 'ai_ml_hybrid'
  ) {
    return withClassic(
      { ...ALL_STRATEGIES_OFF, ai_scanner: true },
      { mode: 'manual', auto_execute: false },
    );
  }

  if (raw === 'STRATEGY_ENGINE' || lower === 'strategy_engine') {
    return withClassic(ALL_STRATEGIES_OFF, { mode: 'ai', auto_execute: true });
  }

  return null;
}
