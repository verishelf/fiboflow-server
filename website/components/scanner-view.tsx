'use client';

import type { ReactNode } from 'react';
import useSWR from 'swr';

import { Card } from '@/components/ui/card';
import { ApiError, fiboflowApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import type { AiAssetRow } from '@/lib/types';

export function ScannerView() {
  const { data, error, isLoading } = useSWR('ai-assets', () => fiboflowApi.getAiAssets(), {
    refreshInterval: 25_000,
  });
  const apiError = error instanceof ApiError ? error : error ? String(error) : null;

  return (
    <div className="space-y-8">
      <div>
        <p className="text-sm font-medium text-accent">Opportunities</p>
        <h2 className="mt-1 text-3xl font-semibold tracking-tight text-white">AI scanner</h2>
        <p className="mt-2 max-w-2xl text-slate-400">
          Ranked universe from <code className="font-mono text-slate-300">GET /ai-assets</code> — same data as the
          mobile asset picker.
        </p>
      </div>

      {apiError ? (
        <div className="rounded-xl border border-loss/40 bg-loss/10 px-4 py-3 text-sm text-loss">
          {typeof apiError === 'string' ? apiError : apiError.message}
        </div>
      ) : null}

      {data?.penny_stock_mode ? (
        <p className="text-sm text-amber-200/90">
          Penny mode on · watchlist {data.penny_watchlist_count ?? 0} symbols
          {data.penny_watchlist_empty ? ' (empty file — run server scan)' : ''}
        </p>
      ) : null}

      <Card title="Ranked rows" subtitle={isLoading ? 'Loading…' : `${data?.assets?.length ?? 0} assets returned`}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-left text-sm">
            <thead>
              <tr className="border-b border-surface-border text-xs uppercase tracking-wider text-slate-500">
                <th className="pb-3 font-medium">#</th>
                <th className="pb-3 font-medium">Symbol</th>
                <th className="pb-3 font-medium">Signal</th>
                <th className="pb-3 font-medium">Score</th>
                <th className="pb-3 font-medium">Conf</th>
                <th className="pb-3 font-medium">Regime</th>
                <th className="pb-3 font-medium">Type</th>
                <th className="pb-3 font-medium">Flags</th>
              </tr>
            </thead>
            <tbody>
              {!(data?.assets ?? []).length ? (
                <tr>
                  <td colSpan={8} className="py-12 text-center text-slate-500">
                    {isLoading ? 'Loading scanner…' : 'No assets.'}
                  </td>
                </tr>
              ) : (
                data!.assets.map((row: AiAssetRow) => <AssetRow key={row.symbol} row={row} />)
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function AssetRow({ row }: { row: AiAssetRow }) {
  return (
    <tr className="border-b border-surface-border/50 hover:bg-surface-2/25">
      <td className="py-3 font-mono text-slate-500">{row.rank ?? '—'}</td>
      <td className="py-3 font-mono font-semibold text-white">{row.symbol}</td>
      <td className="py-3">
        <span
          className={cn(
            'rounded-md px-2 py-0.5 text-xs font-bold',
            row.signal === 'BUY'
              ? 'bg-accent/15 text-accent'
              : row.signal === 'SELL'
                ? 'bg-loss/15 text-loss'
                : 'bg-slate-700 text-slate-300',
          )}>
          {row.signal}
        </span>
      </td>
      <td className="py-3 font-mono text-slate-300">{row.score != null ? row.score.toFixed(2) : '—'}</td>
      <td className="py-3 font-mono text-slate-400">{row.confidence != null ? row.confidence.toFixed(0) : '—'}</td>
      <td className="py-3 text-xs text-slate-500">{row.regime ?? '—'}</td>
      <td className="py-3 text-xs uppercase text-slate-500">{row.asset_type}</td>
      <td className="py-3">
        <div className="flex flex-wrap gap-1">
          {row.in_top_n ? <Chip>Top</Chip> : null}
          {row.ai_selected ? <Chip accent>AI</Chip> : null}
          {row.ml_applied ? <Chip>ML</Chip> : null}
          {row.auto_trade_enabled ? <Chip accent>Auto</Chip> : null}
        </div>
      </td>
    </tr>
  );
}

function Chip({ children, accent: on }: { children: ReactNode; accent?: boolean }) {
  return (
    <span
      className={cn(
        'rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase leading-tight',
        on ? 'bg-accent/20 text-accent' : 'bg-surface-0 text-slate-500 ring-1 ring-surface-border',
      )}>
      {children}
    </span>
  );
}
