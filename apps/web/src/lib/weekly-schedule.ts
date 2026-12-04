import type { DaySchedule } from '../app/clinic/types';

export const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'] as const;

export const DEFAULT_WEEKLY_HOURS: Record<string, DaySchedule> = Object.fromEntries(
  WEEKDAYS.map(day => [day, {
    isOpen: false,
    morningStart: '',
    morningEnd: '',
    eveningStart: '',
    eveningEnd: '',
  }]),
);

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function formatTime(value: unknown): string {
  if (typeof value !== 'string') return '';
  const match = value.trim().match(/^(\d{1,2}):(\d{2})(?::\d{2})?\s*(AM|PM)?$/i);
  if (!match) return '';
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  const period = match[3]?.toUpperCase();
  if (minute > 59 || hour > (period ? 12 : 23) || (period && hour < 1)) return '';
  return `${String(hour % 12 || 12).padStart(2, '0')}:${match[2]} ${period || (hour >= 12 ? 'PM' : 'AM')}`;
}

function parseTimeTo24h(value: string): string | null {
  if (typeof value !== 'string') return null;
  const match = value.trim().match(/^(\d{1,2}):(\d{2})(?::\d{2})?\s*(AM|PM)?$/i);
  if (!match) return null;
  let hour = Number(match[1]);
  const minute = Number(match[2]);
  const period = match[3]?.toUpperCase();
  if (minute > 59 || hour > (period ? 12 : 23) || (period && hour < 1)) return null;
  if (period === 'AM' && hour === 12) hour = 0;
  if (period === 'PM' && hour < 12) hour += 12;
  return `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:00`;
}

interface ClinicHourRow {
  weekday: number;
  opens_at: string;
  closes_at: string;
}

export function serializeWeeklyScheduleToRows(
  weekly: Record<string, DaySchedule>,
): ClinicHourRow[] {
  const rows: ClinicHourRow[] = [];
  WEEKDAYS.forEach((day, idx) => {
    const sched = weekly[day];
    if (!sched || !sched.isOpen) return;
    const pairs: Array<[string, string]> = [
      [sched.morningStart, sched.morningEnd],
      [sched.eveningStart, sched.eveningEnd],
    ];
    for (const [startRaw, endRaw] of pairs) {
      const opens = parseTimeTo24h(startRaw);
      const closes = parseTimeTo24h(endRaw);
      if (!opens || !closes) continue;
      if (closes <= opens) continue;
      rows.push({ weekday: idx, opens_at: opens, closes_at: closes });
    }
  });
  return rows;
}

export function normalizeWeeklySchedule(raw: unknown): Record<string, DaySchedule> {
  if (Array.isArray(raw)) {
    const byDay: Record<string, Array<{ opens_at: string; closes_at: string }>> = {};
    for (const item of raw) {
      if (item && typeof item === 'object' && 'weekday' in item) {
        const dayIdx = Number((item as any).weekday);
        if (dayIdx >= 0 && dayIdx < WEEKDAYS.length) {
          const key = WEEKDAYS[dayIdx];
          (byDay[key] = byDay[key] || []).push({
            opens_at: String((item as any).opens_at || ''),
            closes_at: String((item as any).closes_at || ''),
          });
        }
      }
    }
    return Object.fromEntries(WEEKDAYS.map(day => {
      const windows = (byDay[day] || []).slice().sort((a, b) => a.opens_at.localeCompare(b.opens_at));
      const morning = windows[0];
      const evening = windows[1];
      return [day, {
        isOpen: windows.length > 0,
        morningStart: morning ? formatTime(morning.opens_at) : '',
        morningEnd: morning ? formatTime(morning.closes_at) : '',
        eveningStart: evening ? formatTime(evening.opens_at) : '',
        eveningEnd: evening ? formatTime(evening.closes_at) : '',
      }];
    }));
  }
  const schedule = asRecord(raw);
  return Object.fromEntries(WEEKDAYS.map(day => {
    const entry = schedule[day] ?? schedule[day.toLowerCase()] ?? schedule[day.toUpperCase()];
    const source = asRecord(entry);
    const windows = Array.isArray(entry) ? entry : Array.isArray(source.windows) ? source.windows : [];
    const morning = asRecord(source.morning);
    const evening = asRecord(source.evening);
    const firstWindow = asRecord(windows[0]);
    const secondWindow = asRecord(windows[1]);
    return [day, {
      isOpen: typeof source.isOpen === 'boolean' ? source.isOpen : Array.isArray(entry) && windows.length > 0,
      morningStart: formatTime(source.morningStart ?? morning.start ?? firstWindow.start),
      morningEnd: formatTime(source.morningEnd ?? morning.end ?? firstWindow.end),
      eveningStart: formatTime(source.eveningStart ?? evening.start ?? secondWindow.start),
      eveningEnd: formatTime(source.eveningEnd ?? evening.end ?? secondWindow.end),
    }];
  }));
}
