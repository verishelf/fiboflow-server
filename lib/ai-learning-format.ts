import type { AiLearningInfo } from '@/lib/types';

function strategyLabel(key: string): string {
  const k = key.trim();
  const map: Record<string, string> = {
    standard: 'Standard',
    fibonacci: 'Fibonacci',
    hybrid: 'Hybrid',
    combined: 'Combined',
    AI_SCANNER: 'AI scanner',
    AI_ML_HYBRID: 'AI + ML hybrid',
  };
  return map[k] ?? k.replace(/_/g, ' ');
}

function pctFromRate(v: unknown): string | null {
  if (typeof v !== 'number' || !Number.isFinite(v)) return null;
  const p = v <= 1 && v >= 0 ? v * 100 : v;
  return `${Math.round(p * 10) / 10}%`;
}

function numOrNull(v: unknown): number | null {
  if (typeof v === 'number' && Number.isFinite(v)) return v;
  if (typeof v === 'string' && v.trim() && Number.isFinite(Number(v))) return Number(v);
  return null;
}

/** Plain-English lines for the last AI learning payload (Settings “Last run”). */
export function aiLearningLastRunLines(
  last: NonNullable<AiLearningInfo['last_suggestion']>,
): string[] {
  const lines: string[] = [];

  if (last.created_at) {
    try {
      const d = new Date(last.created_at);
      if (!Number.isNaN(d.getTime())) {
        lines.push(
          `Last updated ${d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}`,
        );
      }
    } catch {
      /* skip */
    }
  }

  const swr = last.strategy_win_rates;
  if (swr && typeof swr === 'object' && Object.keys(swr).length > 0) {
    const parts = Object.entries(swr)
      .map(([k, v]) => {
        const pct = pctFromRate(v);
        if (!pct) return null;
        return `${strategyLabel(k)} ~${pct}`;
      })
      .filter(Boolean) as string[];
    if (parts.length) {
      lines.push(`Model estimates for win rate: ${parts.join(' · ')}`);
    }
  }

  const adj = last.scoring_adjustments;
  if (adj && typeof adj === 'object' && Object.keys(adj).length > 0) {
    const cd = numOrNull(adj.confidence_delta);
    const md = numOrNull(adj.min_confidence_delta);
    const mlN = adj.ml_blend_ai_weight == null ? null : numOrNull(adj.ml_blend_ai_weight);

    const parts: string[] = [];
    if (cd == null) {
      parts.push('confidence tweak not specified');
    } else if (cd === 0) {
      parts.push('confidence scores unchanged');
    } else if (cd > 0) {
      parts.push(`confidence nudged up ${cd} points`);
    } else {
      parts.push(`confidence nudged down ${Math.abs(cd)} points`);
    }

    if (md == null) {
      parts.push('entry threshold unchanged (not specified)');
    } else if (md === 0) {
      parts.push('minimum confidence threshold unchanged');
    } else if (md > 0) {
      parts.push(`harder to enter trades (+${md} on min confidence)`);
    } else {
      parts.push(`easier to enter trades (${md} on min confidence)`);
    }

    if (mlN != null) {
      parts.push(
        `AI vs ML mix set to ${Math.round(mlN * 100)}% rule-based / ${Math.round((1 - mlN) * 100)}% model`,
      );
    } else {
      parts.push('AI/ML mix left at your server default');
    }

    lines.push(parts.join(' · ') + '.');
  }

  const pos = last.recommended_position_size;
  if (pos && typeof pos === 'object' && Object.keys(pos).length > 0) {
    const rm = numOrNull(pos.risk_multiplier);
    if (rm != null && rm !== 1) {
      lines.push(
        rm > 1
          ? `Suggested risk per trade: about ${Math.round((rm - 1) * 100)}% above normal.`
          : `Suggested risk per trade: about ${Math.round((1 - rm) * 100)}% below normal.`,
      );
    } else if (rm === 1) {
      lines.push('Suggested position risk: normal (1× baseline).');
    }
  }

  const mc = last.market_conditions;
  if (mc && typeof mc === 'object') {
    const raw = mc as Record<string, unknown>;
    const cpm = raw.computed_portfolio_metrics as
      | { composite_hint?: unknown; periods?: Record<string, { trend_label?: string; return_pct?: number }> }
      | undefined;
    if (cpm && typeof cpm === 'object') {
      const hint = typeof cpm.composite_hint === 'string' ? cpm.composite_hint.trim() : '';
      if (hint) {
        const nice = hint.replace(/_/g, ' ');
        lines.push(`Portfolio chart trend signal: ${nice}.`);
      }
      const periods = cpm.periods && typeof cpm.periods === 'object' ? cpm.periods : null;
      if (periods) {
        const bits = Object.entries(periods)
          .map(([k, v]) => {
            if (!v || typeof v !== 'object') return null;
            const t = (v as { trend_label?: string }).trend_label;
            const r = (v as { return_pct?: number }).return_pct;
            if (!t && r == null) return null;
            const rr = typeof r === 'number' && Number.isFinite(r) ? ` ${r >= 0 ? '+' : ''}${r.toFixed(2)}%` : '';
            return `${k}: ${String(t || '—').replace(/_/g, ' ')}${rr}`;
          })
          .filter(Boolean) as string[];
        if (bits.length) {
          lines.push(`Equity windows: ${bits.join(' · ')}.`);
        }
      }
    }

    const apr = raw.ai_portfolio_response as
      | { posture?: unknown; curve_assessment?: unknown }
      | undefined;
    if (apr && typeof apr === 'object') {
      const posture = typeof apr.posture === 'string' ? apr.posture.replace(/_/g, ' ') : '';
      const assess = typeof apr.curve_assessment === 'string' ? apr.curve_assessment.trim() : '';
      if (posture) {
        lines.push(`Curve posture: ${posture}.`);
      }
      if (assess) {
        lines.push(assess);
      }
    }

    const fr = (mc as { favored_regimes?: unknown }).favored_regimes;
    const rg = (mc as { regimes?: unknown }).regimes;
    const regimes = Array.isArray(fr) ? fr : Array.isArray(rg) ? rg : [];
    const summary = (mc as { summary?: unknown }).summary;
    if (regimes.length) {
      const nice = regimes.map((r) => String(r).replace(/_/g, ' ')).join(', ');
      lines.push(`Conditions that looked best in history: ${nice}.`);
    }
    if (typeof summary === 'string' && summary.trim()) {
      lines.push(summary.trim());
    }
  }

  if (lines.length === 0) {
    lines.push('No details from the last run yet.');
  }

  return lines;
}
