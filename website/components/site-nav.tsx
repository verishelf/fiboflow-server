'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { getConfiguredApiBase } from '@/lib/api';
import { cn } from '@/lib/cn';

const links = [
  { href: '/', label: 'Dashboard' },
  { href: '/trades', label: 'Trades' },
  { href: '/ai', label: 'Scanner' },
  { href: '/settings', label: 'Settings' },
];

export function SiteNav() {
  const pathname = usePathname();
  const api = getConfiguredApiBase();

  return (
    <header className="flex flex-col gap-4 border-b border-surface-border pb-6 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-center gap-3">
        <div
          className="flex h-10 w-10 items-center justify-center rounded-xl font-mono text-lg font-bold text-surface-0"
          style={{ background: 'linear-gradient(135deg, var(--accent) 0%, #38bdf8 100%)' }}>
          F
        </div>
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-white">Fiboflow</h1>
          <p className="text-xs text-slate-500">
            API{' '}
            <span className="font-mono text-slate-400" title={api}>
              {api.replace(/^https?:\/\//, '')}
            </span>
          </p>
        </div>
      </div>

      <nav className="flex flex-wrap gap-1 rounded-lg bg-surface-1 p-1 ring-1 ring-surface-border">
        {links.map(({ href, label }) => {
          const active = pathname === href || (href !== '/' && pathname.startsWith(href));
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                'rounded-md px-4 py-2 text-sm font-medium transition-colors',
                active
                  ? 'bg-surface-2 text-accent shadow-card'
                  : 'text-slate-400 hover:text-white hover:bg-surface-2/60',
              )}>
              {label}
            </Link>
          );
        })}
      </nav>
    </header>
  );
}
