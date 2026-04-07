/**
 * External scheduler helper: the FiboFlow FastAPI server can run the same scan on a timer
 * (set PENNY_SCAN_SCHEDULER_ENABLED=true). Use this script from any machine that can reach the API.
 *
 * Cron example (9:30 AM America/New_York, weekdays) — triggers server-side scan:
 *   30 9 * * 1-5 curl -sS -X POST "$FIBOFLOW_API_URL/penny-watchlist/scan"
 *
 * Or from the repo (Node 18+):
 *   FIBOFLOW_API_URL=http://127.0.0.1:8000 npx tsx src/pennystock/dailyRunner.ts
 */

const DEFAULT_API = 'http://127.0.0.1:8000';

export async function scanPennyStocksRemote(
  apiBase: string = typeof process !== 'undefined' && process.env?.FIBOFLOW_API_URL
    ? String(process.env.FIBOFLOW_API_URL).trim()
    : DEFAULT_API,
): Promise<unknown> {
  const base = apiBase.replace(/\/$/, '');
  const res = await fetch(`${base}/penny-watchlist/scan`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Penny scan failed: ${res.status} ${txt}`);
  }
  return res.json();
}

/** Poll every `intervalMs` and fire once per NY weekday in the 9:30–9:32 ET window. */
export function startPennyStockDailyRunner(
  apiBase: string,
  intervalMs: number = 30_000,
): () => void {
  let lastKey = '';
  const tick = async () => {
    try {
      const fmt = new Intl.DateTimeFormat('en-US', {
        timeZone: 'America/New_York',
        weekday: 'short',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
      });
      const parts = fmt.formatToParts(new Date());
      const wd = parts.find((p) => p.type === 'weekday')?.value ?? '';
      const hour = parseInt(parts.find((p) => p.type === 'hour')?.value ?? '-1', 10);
      const minute = parseInt(parts.find((p) => p.type === 'minute')?.value ?? '-1', 10);
      const weekend = wd === 'Sat' || wd === 'Sun';
      if (weekend || hour !== 9 || minute < 30 || minute > 32) {
        return;
      }
      const dayKey = new Date().toISOString().slice(0, 10);
      if (lastKey === dayKey) return;
      lastKey = dayKey;
      await scanPennyStocksRemote(apiBase);
      console.info(`[penny-daily] scan completed for ${dayKey}`);
    } catch (e) {
      console.error('[penny-daily]', e);
      lastKey = '';
    }
  };
  const id = setInterval(() => {
    void tick();
  }, intervalMs);
  void tick();
  return () => clearInterval(id);
}

async function main(): Promise<void> {
  const out = await scanPennyStocksRemote();
  console.log(JSON.stringify(out, null, 2));
}

const runCli =
  typeof process !== 'undefined' &&
  (process.argv[1]?.includes('dailyRunner') ?? false);

if (runCli) {
  main().catch((e) => {
    console.error(e);
    process.exit(1);
  });
}
