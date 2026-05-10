'use client';

import useSWR from 'swr';

import { Card } from '@/components/ui/card';
import { ApiError, fiboflowApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import type { TradeRow } from '@/lib/types';

export function TradesView() {
  const { data: trades, error } = useSWR('trades-all', () => fiboflowApi.getTrades(200), {
    refreshInterval: 20_000,
  });

  const apiError = error instanceof ApiError ? error : error ? String(error) : null;

  return (
    <div className="space-y-8">
      <div>
        <p className="text-sm font-medium text-accent">History</p>
        <h2 className="mt-1 text-3xl font-semibold tracking-tight text-white">Trades</h2>
        <p className="mt-2 text-slate-400">Newest first from <code className="font-mono text-slate-300">GET /trades</code></p>
      </div>

      {apiError ? (
        <div className="rounded-xl border border-loss/40 bg-loss/10 px-4 py-3 text-sm text-loss">
          {typeof apiError === 'string' ? apiError : apiError.message}
        </div>
      ) : null}

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead>
              <tr className="border-b border-surface-border text-xs uppercase tracking-wider text-slate-500">
                <th className="pb-3 font-medium">Time</th>
                <th className="pb-3 font-medium">Symbol</th>
                <th className="pb-3 font-medium">Side</th>
                <th className="pb-3 font-medium">Strategy</th>
                <th className="pb-3 font-medium">Mode</th>
                <th className="pb-3 font-medium text-right">Qty</th>
                <th className="pb-3 font-medium text-right">Price</th>
                <th className="pb-3 font-medium text-right">PnL</th>
              </tr>
            </thead>
            <tbody>
              {!trades?.length ? (
                <tr>
                  <td colSpan={8} className="py-12 text-center text-slate-500">
                    {trades ? 'No trades returned.' : 'Loading…'}
                  </td>
                </tr>
              ) : (
                trades.map((t: TradeRow, i: number) => (
                  <TradeRow key={t.id ?? `${t.created_at}-${i}`} t={t} />
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function TradeRow({ t }: { t: TradeRow }) {
  const side = String(t.side).toUpperCase();
  const pnl = t.pnl != null ? parseFloat(String(t.pnl)) : NaN;
  const pnlTone = Number.isFinite(pnl) ? (pnl > 0 ? 'text-profit' : pnl < 0 ? 'text-loss' : 'text-slate-400') : 'text-slate-400';
  return (
    <tr className="border-b border-surface-border/50 transition-colors hover:bg-surface-2/30">
      <td className="py-3 font-mono text-xs text-slate-500">{t.created_at ? formatShort(t.created_at) : '—'}</td>
      <td className="py-3 font-mono font-medium text-white">{t.symbol}</td>
      <td className="py-3">
        <span
          className={cn(
            'rounded-md px-2 py-0.5 text-xs font-semibold',
            side === 'BUY' ? 'bg-accent/15 text-accent' : 'bg-loss/15 text-loss',
          )}>
          {side}
        </span>
      </td>
      <td className="py-3 text-slate-400">{t.strategy}</td>
      <td className="py-3 text-xs uppercase text-slate-500">{t.paper_or_live}</td>
      <td className="py-3 text-right font-mono text-slate-300">{t.qty ?? '—'}</td>
      <td className="py-3 text-right font-mono text-slate-400">{t.price ?? '—'}</td>
      <td className={cn('py-3 text-right font-mono font-medium', pnlTone)}>
        {t.pnl != null && t.pnl !== '' ? String(t.pnl) : '—'}
      </td>
    </tr>
  );
}

function formatShort(iso: string) {
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}
