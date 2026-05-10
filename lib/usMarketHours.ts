/**
 * US equity regular trading hours (NYSE/Nasdaq): Mon–Fri 9:30 AM – 4:00 PM America/New_York,
 * excluding NYSE full-day closures. Display times use America/Los_Angeles (PST/PDT).
 */

import { formatAppDate, formatAppTime } from '@/lib/appDateTime';

export type UsEquityMarketSummary = {
  isOpen: boolean;
  headline: string;
  detailLine: string;
  /** Today's 9:30–4:00 ET session expressed in Pacific, when today is a session day. */
  pacificSessionRange: string | null;
};

type NyClock = {
  y: number;
  m: number;
  d: number;
  hour: number;
  minute: number;
  weekday: number;
  minuteOfDay: number;
};

/** Full-day NYSE closures (America/New_York calendar date). Extend as needed. */
const NYSE_HOLIDAYS = new Set<string>([
  '2024-01-01',
  '2024-01-15',
  '2024-02-19',
  '2024-03-29',
  '2024-05-27',
  '2024-06-19',
  '2024-07-04',
  '2024-09-02',
  '2024-11-28',
  '2024-12-25',
  '2025-01-01',
  '2025-01-20',
  '2025-02-17',
  '2025-04-18',
  '2025-05-26',
  '2025-06-19',
  '2025-07-04',
  '2025-09-01',
  '2025-11-27',
  '2025-12-25',
  '2026-01-01',
  '2026-01-19',
  '2026-02-16',
  '2026-04-03',
  '2026-05-25',
  '2026-06-19',
  '2026-07-03',
  '2026-09-07',
  '2026-11-26',
  '2026-12-25',
  '2027-01-01',
  '2027-01-18',
  '2027-02-15',
  '2027-03-26',
  '2027-05-31',
  '2027-06-18',
  '2027-07-05',
  '2027-09-06',
  '2027-11-25',
  '2027-12-24',
]);

const OPEN_MIN = 9 * 60 + 30;
const CLOSE_MIN = 16 * 60;
const PACIFIC_TZ = 'America/Los_Angeles';

function getNyClock(date: Date): NyClock {
  const f = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York',
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    weekday: 'short',
  });
  const parts = f.formatToParts(date);
  const map: Record<string, string> = {};
  for (const p of parts) {
    if (p.type !== 'literal') map[p.type] = p.value;
  }
  const y = Number(map.year);
  const m = Number(map.month);
  const d = Number(map.day);
  const hour = Number(map.hour);
  const minute = Number(map.minute);
  const wd = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(map.weekday ?? '???');
  return { y, m, d, hour, minute, weekday: wd, minuteOfDay: hour * 60 + minute };
}

function nyDateKey(ny: Pick<NyClock, 'y' | 'm' | 'd'>): string {
  return `${ny.y}-${String(ny.m).padStart(2, '0')}-${String(ny.d).padStart(2, '0')}`;
}

/** Find UTC instant when clocks in New York show y-m-d at hour:minute. */
function findUtcForNyWall(y: number, m: number, d: number, hour: number, minute: number): Date | null {
  const mid = Date.UTC(y, m - 1, d, 12, 0, 0);
  for (let t = mid - 20 * 3600000; t <= mid + 20 * 3600000; t += 60000) {
    const cand = new Date(t);
    const ny = getNyClock(cand);
    if (ny.y === y && ny.m === m && ny.d === d && ny.hour === hour && ny.minute === minute) return cand;
  }
  return null;
}

function isSessionDay(ny: NyClock): boolean {
  const key = nyDateKey(ny);
  return ny.weekday >= 1 && ny.weekday <= 5 && !NYSE_HOLIDAYS.has(key);
}

function isRthOpen(now: Date, ny: NyClock): boolean {
  return isSessionDay(ny) && ny.minuteOfDay >= OPEN_MIN && ny.minuteOfDay < CLOSE_MIN;
}

function pacificZoneAbbrev(d: Date): string {
  return (
    new Intl.DateTimeFormat('en-US', {
      timeZone: PACIFIC_TZ,
      timeZoneName: 'short',
    })
      .formatToParts(d)
      .find((p) => p.type === 'timeZoneName')?.value ?? ''
  );
}

function formatPacificTime(d: Date, withZone: boolean): string {
  const t = formatAppTime(d, { timeZone: PACIFIC_TZ });
  if (!withZone) return t;
  const tz = pacificZoneAbbrev(d);
  return tz ? `${t} ${tz}` : t;
}

function formatPacificDateTime(d: Date): string {
  const wd = new Intl.DateTimeFormat('en-US', { timeZone: PACIFIC_TZ, weekday: 'short' }).format(d);
  const datePart = formatAppDate(d, { timeZone: PACIFIC_TZ });
  const timePart = formatAppTime(d, { timeZone: PACIFIC_TZ });
  const tz = pacificZoneAbbrev(d);
  return `${wd} ${datePart} ${timePart}${tz ? ` ${tz}` : ''}`;
}

function findNextSessionOpenUtc(from: Date): Date | null {
  const end = from.getTime() + 12 * 86400000;
  for (let t = Math.ceil((from.getTime() + 1) / 60000) * 60000; t <= end; t += 60000) {
    const ny = getNyClock(new Date(t));
    if (!isSessionDay(ny) || ny.hour !== 9 || ny.minute !== 30) continue;
    const open = findUtcForNyWall(ny.y, ny.m, ny.d, 9, 30);
    if (open && open.getTime() > from.getTime()) return open;
  }
  return null;
}

function todayPacificSessionRange(ny: NyClock): string | null {
  if (!isSessionDay(ny)) return null;
  const o = findUtcForNyWall(ny.y, ny.m, ny.d, 9, 30);
  const c = findUtcForNyWall(ny.y, ny.m, ny.d, 16, 0);
  if (!o || !c) return null;
  return `${formatPacificTime(o, false)}–${formatPacificTime(c, true)}`;
}

/**
 * Summary for dashboard: market open vs closed and next change in Pacific Time.
 */
export function getUsEquityMarketSummary(now: Date = new Date()): UsEquityMarketSummary {
  const ny = getNyClock(now);
  const open = isRthOpen(now, ny);
  const range = todayPacificSessionRange(ny);
  const baseDetail = range
    ? `Regular hours today (PT): ${range}`
    : 'Regular hours: Mon–Fri 9:30 AM–4:00 PM Eastern';

  if (open) {
    const closeUtc = findUtcForNyWall(ny.y, ny.m, ny.d, 16, 0);
    const closeStr = closeUtc ? formatPacificTime(closeUtc, true) : '4:00 PM';
    return {
      isOpen: true,
      headline: 'Market open',
      detailLine: `Closes ${closeStr} · ${baseDetail}`,
      pacificSessionRange: range,
    };
  }

  const next = findNextSessionOpenUtc(now);
  const openStr = next ? formatPacificDateTime(next) : 'next session day';
  const cryptoHint = 'Crypto trades 24/7';
  return {
    isOpen: false,
    headline: 'US stocks closed · Crypto 24/7',
    detailLine: next
      ? `${cryptoHint} · Opens ${openStr} · ${baseDetail}`
      : `${cryptoHint} · ${baseDetail}`,
    pacificSessionRange: range,
  };
}
