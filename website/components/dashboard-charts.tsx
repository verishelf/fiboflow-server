'use client';

import { useMemo, useState } from 'react';
import useSWR from 'swr';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { Card } from '@/components/ui/card';
import { ApiError, fiboflowApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import type { PerformanceRow } from '@/lib/types';

const PERIODS = ['1D', '1W', '1M', '1A'] as const;
type Period = (typeof PERIODS)[number];

const PIE_COLORS = ['#22d3a6', '#38bdf8', '#a78bfa', '#fbbf24', '#f87171', '#94a3b8', '#34d399'];

export function DashboardCharts({ liveEquity }: { liveEquity?: string }) {
  const [period, setPeriod] = useState<Period>('1W');

  const { data: portfolio, error: portErr } = useSWR(
    ['portfolio-history', period],
    () => fiboflowApi.getPortfolioHistory({ period }),
    { refreshInterval: 30_000 },
  );
  const { data: perfRows, error: perfErr } = useSWR('performance-strategies', () => fiboflowApi.getPerformance(), {
    refreshInterval: 30_000,
  });
  const { data: exitAttr } = useSWR(
    'performance-exit-reasons',
    () => fiboflowApi.getPerformanceByExitReason({ limit: 600, days: 90 }),
    { refreshInterval: 60_000 },
  );

  const lineData = useMemo(() => {
    if (!portfolio || portfolio.status !== 'ok' || !portfolio.equity?.length) return [];
    const eq = portfolio.equity;
    const ts = portfolio.timestamps;
    const cur = liveEquity != null ? parseFloat(String(liveEquity).replace(/,/g, '')) : NaN;
    return eq.map((v, i) => {
      const isLast = i === eq.length - 1;
      const val = isLast && Number.isFinite(cur) ? cur : v;
      return {
        i,
        t: formatTick(ts[i], period),
        equity: val,
        raw: ts[i],
      };
    });
  }, [portfolio, liveEquity, period]);

  const barData = useMemo(() => {
    const raw = perfRows;
    const rows: PerformanceRow[] = Array.isArray(raw) ? raw : raw ? [raw] : [];
    return rows.map((r) => ({
      strategy: truncateStr(String(r.strategy), 14),
      pnl: Number(r.total_pnl ?? 0),
      trades: Number(r.trades_count ?? 0),
    }));
  }, [perfRows]);

  const pieData = useMemo(() => {
    const items = exitAttr?.by_exit_reason ?? [];
    return items
      .filter((b) => Math.abs(b.pnl_sum) > 1e-6 || b.trades > 0)
      .map((b) => ({
        name: String(b.reason).replace(/_/g, ' '),
        value: Math.abs(b.pnl_sum),
        pnl: b.pnl_sum,
        trades: b.trades,
      }))
      .slice(0, 8);
  }, [exitAttr]);

  const chartError =
    portErr instanceof ApiError
      ? portErr.message
      : perfErr instanceof ApiError
        ? perfErr.message
        : null;

  return (
    <div className="space-y-6">
      <Card
        title="Portfolio equity"
        subtitle="Alpaca portfolio history — same series as the mobile chart"
        action={
          <div className="flex gap-1 rounded-lg bg-surface-0 p-1 ring-1 ring-surface-border">
            {PERIODS.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPeriod(p)}
                className={cn(
                  'rounded-md px-3 py-1.5 text-xs font-semibold transition-colors',
                  period === p ? 'bg-accent/20 text-accent' : 'text-slate-500 hover:text-white',
                )}>
                {p}
              </button>
            ))}
          </div>
        }>
        {chartError ? <p className="text-sm text-loss">{chartError}</p> : null}
        {!lineData.length ? (
          <p className="py-12 text-center text-sm text-slate-500">
            {portfolio?.status === 'error' || portfolio?.status === 'disconnected'
              ? portfolio.detail || 'Portfolio history unavailable (check API keys / broker).'
              : 'No equity points for this range.'}
          </p>
        ) : (
          <div className="h-72 w-full min-h-[280px]">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={lineData} margin={{ top: 8, right: 8, left: 4, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" vertical={false} />
                <XAxis dataKey="t" tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={{ stroke: '#334155' }} />
                <YAxis
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  axisLine={{ stroke: '#334155' }}
                  tickFormatter={(v) => formatCompactUsd(v)}
                  width={56}
                />
                <Tooltip content={<EquityTooltip />} />
                <Line type="monotone" dataKey="equity" stroke="#22d3a6" strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Strategy PnL" subtitle="Rolling totals from GET /performance">
          {!barData.length ? (
            <p className="py-8 text-center text-sm text-slate-500">No performance rows yet.</p>
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={barData} layout="vertical" margin={{ top: 8, right: 8, left: 8, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" horizontal={false} />
                  <XAxis type="number" tick={{ fill: '#94a3b8', fontSize: 11 }} tickFormatter={(v) => formatCompactUsd(v)} />
                  <YAxis type="category" dataKey="strategy" width={88} tick={{ fill: '#94a3b8', fontSize: 10 }} />
                  <Tooltip
                    cursor={{ fill: 'rgba(34,211,166,0.06)' }}
                    contentStyle={{
                      backgroundColor: '#0f1419',
                      border: '1px solid rgba(148,163,184,0.2)',
                      borderRadius: '8px',
                    }}
                    labelStyle={{ color: '#e2e8f0' }}
                    formatter={(value: number) => [`$${value.toFixed(2)}`, 'PnL']}
                  />
                  <Bar dataKey="pnl" radius={[0, 4, 4, 0]}>
                    {barData.map((e, i) => (
                      <Cell key={i} fill={e.pnl >= 0 ? '#4ade80' : '#f87171'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card title="P/L by exit reason" subtitle="Last ~90 days of closed trades with attribution">
          {!pieData.length ? (
            <p className="py-8 text-center text-sm text-slate-500">No attributed exits in window.</p>
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={pieData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={52}
                    outerRadius={84}
                    paddingAngle={2}>
                    {pieData.map((_, i) => (
                      <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} stroke="rgba(15,20,25,0.9)" strokeWidth={1} />
                    ))}
                  </Pie>
                  <Tooltip content={<PieTooltip />} />
                  <Legend
                    wrapperStyle={{ fontSize: '11px', paddingTop: 8 }}
                    formatter={(value) => <span className="text-slate-400">{value}</span>}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

function EquityTooltip({ active, payload }: { active?: boolean; payload?: { payload: { equity: number; raw?: string } }[] }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="rounded-lg border border-surface-border bg-surface-1 px-3 py-2 text-xs shadow-xl">
      <p className="font-mono text-slate-300">{p.raw ? new Date(p.raw).toLocaleString() : ''}</p>
      <p className="mt-1 font-mono text-accent">Equity ${Number(p.equity).toLocaleString(undefined, { minimumFractionDigits: 2 })}</p>
    </div>
  );
}

function PieTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: { payload: { name: string; pnl: number; trades: number } }[];
}) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="rounded-lg border border-surface-border bg-surface-1 px-3 py-2 text-xs shadow-xl">
      <p className="font-medium capitalize text-white">{p.name}</p>
      <p className={cn('font-mono', p.pnl >= 0 ? 'text-profit' : 'text-loss')}>
        PnL ${p.pnl.toFixed(2)}
      </p>
      <p className="text-slate-500">{p.trades} trades</p>
    </div>
  );
}

function formatTick(iso: string | undefined, period: Period) {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    if (period === '1D') return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
    if (period === '1W' || period === '1M') return `${d.getMonth() + 1}/${d.getDate()}`;
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  } catch {
    return iso.slice(0, 10);
  }
}

function formatCompactUsd(n: number) {
  if (!Number.isFinite(n)) return '—';
  if (Math.abs(n) >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (Math.abs(n) >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return n.toFixed(0);
}

function truncateStr(s: string, n: number) {
  return s.length <= n ? s : `${s.slice(0, n - 1)}…`;
}
