import type { PerformanceRow, StrategyAnalyticsRow } from '@/lib/types';

export type AnalyticsPresetKind = 'all' | '30d' | '90d';

export type BestStrategyInsight =
  | {
      mode: 'analytics';
      windowLabel: string;
      strategy: string;
      totalPnl: number;
      winRate: number;
      profitFactor: number | null;
      tradesWithPnl: number;
      avgPnlPerTrade: number;
      caveat: string | null;
    }
  | {
      mode: 'legacy';
      windowLabel: string;
      strategy: string;
      totalPnl: number;
      winRate: number;
      tradesCount: number;
      drawdown: number;
      caveat: string | null;
    }
  | { mode: 'empty'; message: string };

function windowLabel(preset: AnalyticsPresetKind): string {
  switch (preset) {
    case '30d':
      return 'last 30 days';
    case '90d':
      return 'last 90 days';
    default:
      return 'all history';
  }
}

function caveatForSample(n: number): string | null {
  if (n >= 8) return null;
  if (n >= 5) return 'Moderate sample — 8+ closes per strategy gives a steadier read.';
  if (n >= 3) return 'Small sample — a few more closed trades will sharpen this ranking.';
  return 'Very few closes — treat rank as tentative until more trades settle.';
}

function compareByRealizedProfit(a: StrategyAnalyticsRow, b: StrategyAnalyticsRow): number {
  const pnl = b.total_pnl - a.total_pnl;
  if (Math.abs(pnl) > 1e-6) return pnl;
  const apf = a.profit_factor ?? -1;
  const bpf = b.profit_factor ?? -1;
  if (bpf !== apf) return bpf - apf;
  if (b.win_rate !== a.win_rate) return b.win_rate - a.win_rate;
  return b.trades_with_pnl - a.trades_with_pnl;
}

/**
 * Pick the strategy that maximizes realized (closed-trade) PnL using the same per-strategy
 * rows that power the Dashboard performance graphs. Tie-breakers: profit factor, win rate,
 * then number of closes.
 */
export function buildBestStrategyInsight(params: {
  analytics: StrategyAnalyticsRow[] | null | undefined;
  legacyPerf: PerformanceRow[];
  analyticsPreset: AnalyticsPresetKind;
}): BestStrategyInsight {
  const wl = windowLabel(params.analyticsPreset);
  const withCloses = (params.analytics ?? []).filter((r) => (r.trades_with_pnl ?? 0) > 0);
  if (withCloses.length > 0) {
    const sorted = [...withCloses].sort(compareByRealizedProfit);
    const best = sorted[0]!;
    return {
      mode: 'analytics',
      windowLabel: wl,
      strategy: best.strategy,
      totalPnl: best.total_pnl,
      winRate: best.win_rate,
      profitFactor: best.profit_factor,
      tradesWithPnl: best.trades_with_pnl,
      avgPnlPerTrade: best.avg_pnl_per_trade,
      caveat: caveatForSample(best.trades_with_pnl),
    };
  }

  const legacy = (params.legacyPerf ?? []).filter((r) => (r.trades_count ?? 0) > 0);
  if (legacy.length > 0) {
    const sorted = [...legacy].sort(
      (a, b) => b.total_pnl - a.total_pnl || b.trades_count - a.trades_count,
    );
    const best = sorted[0]!;
    return {
      mode: 'legacy',
      windowLabel: wl,
      strategy: best.strategy,
      totalPnl: best.total_pnl,
      winRate: best.win_rate,
      tradesCount: best.trades_count,
      drawdown: best.drawdown,
      caveat:
        best.trades_count < 5
          ? 'Coarse snapshot only — expand Advanced analytics for profit-factor and win-rate bars from full trade history.'
          : null,
    };
  }

  return {
    mode: 'empty',
    message:
      'No realized PnL by strategy yet. Rankings appear after positions close and trades show up in performance.',
  };
}
