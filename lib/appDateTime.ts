/**
 * User-visible date/time: "Jan 07, 2026" and "1:20pm" (12-hour, lowercase am/pm).
 * Use for labels only; APIs still exchange ISO-8601 strings.
 */

export type AppDateTimeOpts = {
  /** IANA zone, e.g. America/Los_Angeles */
  timeZone?: string;
};

export type AppTimeOpts = AppDateTimeOpts & {
  /** Include seconds, e.g. 1:20:05pm */
  withSeconds?: boolean;
};

function toValidDate(input: Date | string | number): Date | null {
  const d = input instanceof Date ? input : new Date(input);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** "Jan 07, 2026" */
export function formatAppDate(input: Date | string | number, opts?: AppDateTimeOpts): string {
  const d = toValidDate(input);
  if (!d) return '';
  const parts = new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: '2-digit',
    year: 'numeric',
    ...(opts?.timeZone ? { timeZone: opts.timeZone } : {}),
  }).formatToParts(d);
  const month = parts.find((p) => p.type === 'month')?.value ?? '';
  const dayRaw = parts.find((p) => p.type === 'day')?.value ?? '';
  const year = parts.find((p) => p.type === 'year')?.value ?? '';
  const day = dayRaw.padStart(2, '0');
  return `${month} ${day}, ${year}`;
}

/** "1:20pm" or "1:20:05pm" with withSeconds */
export function formatAppTime(input: Date | string | number, opts?: AppTimeOpts): string {
  const d = toValidDate(input);
  if (!d) return '';
  const parts = new Intl.DateTimeFormat('en-US', {
    hour: 'numeric',
    minute: '2-digit',
    second: opts?.withSeconds ? '2-digit' : undefined,
    hour12: true,
    ...(opts?.timeZone ? { timeZone: opts.timeZone } : {}),
  }).formatToParts(d);
  let h = '';
  let m = '';
  let s = '';
  let ap = '';
  for (const p of parts) {
    if (p.type === 'hour') h = p.value;
    else if (p.type === 'minute') m = p.value;
    else if (p.type === 'second') s = p.value;
    else if (p.type === 'dayPeriod') ap = p.value.toLowerCase();
  }
  if (!h || !m) return '';
  const body = opts?.withSeconds && s ? `${h}:${m}:${s}` : `${h}:${m}`;
  if (ap) return `${body}${ap}`;
  const raw = new Intl.DateTimeFormat('en-US', {
    hour: 'numeric',
    minute: '2-digit',
    second: opts?.withSeconds ? '2-digit' : undefined,
    hour12: true,
    ...(opts?.timeZone ? { timeZone: opts.timeZone } : {}),
  }).format(d);
  return raw.replace(/\s+([AP]M)$/i, (_, suf: string) => suf.toLowerCase()).replace(/\s/g, '');
}

/** "Jan 07, 2026 1:20pm" */
export function formatAppDateTime(input: Date | string | number, opts?: AppTimeOpts): string {
  const d = toValidDate(input);
  if (!d) return '';
  const dateStr = formatAppDate(d, opts);
  const timeStr = formatAppTime(d, opts);
  if (!dateStr || !timeStr) return dateStr || timeStr;
  return `${dateStr} ${timeStr}`;
}

/** Format YYYY-MM-DD or ISO datetime strings for display as "Jan 07, 2026". */
export function formatAppDateFromApiHint(isoOrYmd: string): string {
  const s = (isoOrYmd || '').trim();
  if (!s) return '';
  const ymd = s.slice(0, 10);
  if (/^\d{4}-\d{2}-\d{2}$/.test(ymd)) {
    const [y, mo, day] = ymd.split('-').map((x) => parseInt(x, 10));
    if (!Number.isFinite(y) || !Number.isFinite(mo) || !Number.isFinite(day)) return s;
    return formatAppDate(new Date(y, mo - 1, day));
  }
  return formatAppDate(s);
}
