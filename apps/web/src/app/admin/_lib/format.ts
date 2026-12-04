export function fmtCount(value: number | null | undefined): string {
  return new Intl.NumberFormat('en-US').format(Math.round(value ?? 0));
}

export function fmtDecimal(value: number | null | undefined, digits = 1): string {
  return new Intl.NumberFormat('en-US', { maximumFractionDigits: digits }).format(value ?? 0);
}

export function fmtUsd(value: number | null | undefined): string {
  const v = value ?? 0;
  const digits = v !== 0 && Math.abs(v) < 0.1 ? 4 : 2;
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(v);
}

export function fmtMs(value: number | null | undefined): string {
  if (value === null || value === undefined) return '–';
  if (value >= 10_000) return `${fmtDecimal(value / 1000, 1)} s`;
  return `${fmtCount(value)} ms`;
}

export function fmtDuration(seconds: number | null | undefined): string {
  const s = Math.max(0, Math.round(seconds ?? 0));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const rest = s % 60;
  if (m < 60) return rest ? `${m}m ${rest}s` : `${m}m`;
  const h = Math.floor(m / 60);
  return m % 60 ? `${h}h ${m % 60}m` : `${h}h`;
}

export function fmtRelative(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return 'never';
  const diff = Math.round((now - new Date(iso).getTime()) / 1000);
  const future = diff < 0;
  const a = Math.abs(diff);
  if (a < 45) return 'just now';
  if (a >= 86_400 * 45) {
    return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  }
  const text =
    a < 3600 ? `${Math.round(a / 60)} min` : a < 86_400 ? `${Math.round(a / 3600)} h` : `${Math.round(a / 86_400)} d`;
  return future ? `in ${text}` : `${text} ago`;
}

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '–';
  return new Date(iso).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function fmtBucket(iso: string, bucket: 'hour' | 'day'): string {
  const d = new Date(iso);
  return bucket === 'hour'
    ? d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}

export function delta(value: number, previous: number): { pct: number | null; direction: 'up' | 'down' | 'flat' } {
  if (previous === 0) return { pct: value === 0 ? 0 : null, direction: value > 0 ? 'up' : 'flat' };
  const change = ((value - previous) / previous) * 100;
  return { pct: change, direction: Math.abs(change) < 0.5 ? 'flat' : change > 0 ? 'up' : 'down' };
}

export function pct(used: number, limit: number): number {
  if (!limit) return 0;
  return Math.min(100, Math.max(0, (used / limit) * 100));
}
