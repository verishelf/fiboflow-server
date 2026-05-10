import type { Metadata } from 'next';
import { Inter, JetBrains_Mono } from 'next/font/google';

import { SiteNav } from '@/components/site-nav';

import './globals.css';

const inter = Inter({
  subsets: ['latin'],
  variable: '--font-sans',
  display: 'swap',
});

const mono = JetBrains_Mono({
  subsets: ['latin'],
  variable: '--font-mono',
  display: 'swap',
});

export const metadata: Metadata = {
  title: 'Fiboflow — Trading command center',
  description: 'Web dashboard for the Fiboflow Alpaca auto-trader API',
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${inter.variable} ${mono.variable}`}>
      <body className="font-sans antialiased bg-grid">
        <div className="mx-auto flex min-h-screen max-w-7xl flex-col px-4 pb-16 pt-6 sm:px-6 lg:px-8">
          <SiteNav />
          <main className="mt-8 flex-1">{children}</main>
          <footer className="mt-16 border-t border-surface-border pt-8 text-center text-sm text-slate-500">
            Fiboflow connects to your{' '}
            <span className="font-mono text-slate-400">FastAPI</span> server — same backend as the mobile app.
          </footer>
        </div>
      </body>
    </html>
  );
}
