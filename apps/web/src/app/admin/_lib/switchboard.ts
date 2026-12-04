import { outcomeGroup, type OutcomeGroup } from './labels';

export interface TickInput {
  id: string;
  started_at: string;
  duration_seconds: number;
  outcome: string | null;
  live: boolean;
  flagged: boolean;
}

export interface PlacedTick {
  id: string;
  x: number;
  height: number;
  group: OutcomeGroup;
  live: boolean;
  flagged: boolean;
}

export const MIN_TICK = 0.14;

export function placeTicks(ticks: TickInput[], start: string, end: string): PlacedTick[] {
  const from = new Date(start).getTime();
  const to = new Date(end).getTime();
  const span = Math.max(1, to - from);
  const longest = Math.max(60, ...ticks.map((t) => t.duration_seconds));
  const scale = Math.sqrt(longest);
  return ticks
    .map((t) => {
      const at = new Date(t.started_at).getTime();
      const x = Math.min(1, Math.max(0, (at - from) / span));
      const height = MIN_TICK + (1 - MIN_TICK) * Math.min(1, Math.sqrt(Math.max(0, t.duration_seconds)) / scale);
      return {
        id: t.id,
        x,
        height,
        group: t.live ? 'none' : outcomeGroup(t.outcome),
        live: t.live,
        flagged: t.flagged,
      } satisfies PlacedTick;
    })
    .sort((a, b) => a.x - b.x);
}

export function axisMarks(start: string, end: string, bucket: 'hour' | 'day'): { x: number; at: string }[] {
  const from = new Date(start).getTime();
  const to = new Date(end).getTime();
  const step = bucket === 'hour' ? 3 * 3600_000 : to - from > 10 * 86_400_000 ? 5 * 86_400_000 : 86_400_000;
  const first = new Date(from);
  if (bucket === 'hour') first.setUTCMinutes(0, 0, 0);
  else first.setUTCHours(0, 0, 0, 0);
  const marks: { x: number; at: string }[] = [];
  for (let t = first.getTime() + step; t < to; t += step) {
    marks.push({ x: (t - from) / (to - from), at: new Date(t).toISOString() });
  }
  return marks;
}
