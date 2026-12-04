export function ageInfo(
  lastActivityAt: string | null | undefined,
  category: string,
  status: string,
  nowMs: number = Date.now(),
): { label: string; tone: 'muted' | 'warn' | 'bad'; hours: number } {
  if (!lastActivityAt) return { label: '—', tone: 'muted', hours: 0 };
  const ts = new Date(lastActivityAt).getTime();
  if (Number.isNaN(ts)) return { label: '—', tone: 'muted', hours: 0 };
  const hours = Math.max(0, (nowMs - ts) / 3_600_000);
  let label = `${Math.floor(hours * 60)} m waiting`;
  if (hours >= 48) label = `${Math.floor(hours / 24)} d waiting`;
  else if (hours >= 1) label = `${Math.floor(hours)} h waiting`;

  const isUrgentType = (category === 'bug' || category === 'help') && status !== 'resolved';
  if (!isUrgentType) return { label, tone: 'muted', hours };
  if (hours > 72) return { label, tone: 'bad', hours };
  if (hours > 24) return { label, tone: 'warn', hours };
  return { label, tone: 'muted', hours };
}

export function isTypingTarget(target: EventTarget | null): boolean {
  if (!target || typeof target !== 'object') return false;
  const el = target as { tagName?: string; isContentEditable?: boolean };
  const tag = (el.tagName || '').toUpperCase();
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || Boolean(el.isContentEditable);
}
