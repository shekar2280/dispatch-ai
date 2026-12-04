import { describe, expect, it } from 'vitest';
import { parseRange } from '@/app/admin/_hooks/useAdminRange';
import { delta, fmtDuration, fmtMs, fmtRelative, fmtUsd, pct } from '@/app/admin/_lib/format';
import { endReasonLabel, outcomeGroup } from '@/app/admin/_lib/labels';
import { MIN_TICK, axisMarks, placeTicks } from '@/app/admin/_lib/switchboard';

const start = '2026-12-02T00:00:00.000Z';
const end = '2026-12-03T00:00:00.000Z';

describe('admin range', () => {
  it('accepts only known ranges and falls back otherwise', () => {
    expect(parseRange('24h')).toBe('24h');
    expect(parseRange('30d')).toBe('30d');
    expect(parseRange('90d')).toBe('7d');
    expect(parseRange(null, '24h')).toBe('24h');
  });
});

describe('switchboard placement', () => {
  const tick = (id: string, at: string, duration: number, outcome: string | null = 'booking', live = false) => ({
    id,
    started_at: at,
    duration_seconds: duration,
    outcome,
    live,
    flagged: false,
  });

  it('places calls on the time axis in order and clamps to the window', () => {
    const placed = placeTicks(
      [
        tick('late', '2026-12-02T18:00:00.000Z', 60),
        tick('early', '2026-12-02T06:00:00.000Z', 60),
        tick('before', '2026-12-01T20:00:00.000Z', 60),
      ],
      start,
      end,
    );
    expect(placed.map((p) => p.id)).toEqual(['before', 'early', 'late']);
    expect(placed[0].x).toBe(0);
    expect(placed[1].x).toBeCloseTo(0.25);
    expect(placed[2].x).toBeCloseTo(0.75);
  });

  it('scales height by call length with a visible minimum', () => {
    const [zero, long] = placeTicks(
      [tick('zero', '2026-12-02T01:00:00.000Z', 0), tick('long', '2026-12-02T02:00:00.000Z', 600)],
      start,
      end,
    );
    expect(zero.height).toBe(MIN_TICK);
    expect(long.height).toBe(1);
  });

  it('colours by outcome group and treats live calls separately', () => {
    const placed = placeTicks(
      [
        tick('a', '2026-12-02T01:00:00.000Z', 30, 'booking'),
        tick('b', '2026-12-02T02:00:00.000Z', 30, 'inquiry'),
        tick('c', '2026-12-02T03:00:00.000Z', 30, 'failed'),
        tick('d', '2026-12-02T04:00:00.000Z', 30, null, true),
      ],
      start,
      end,
    );
    expect(placed.map((p) => p.group)).toEqual(['booked', 'handled', 'failed', 'none']);
    expect(placed[3].live).toBe(true);
  });

  it('draws axis marks inside the window', () => {
    const marks = axisMarks(start, end, 'hour');
    expect(marks.length).toBe(7);
    expect(marks.every((m) => m.x > 0 && m.x < 1)).toBe(true);
  });
});

describe('admin labels', () => {
  it('groups outcomes into the five switchboard colours', () => {
    expect(outcomeGroup('booking')).toBe('booked');
    expect(outcomeGroup('emergency')).toBe('handled');
    expect(outcomeGroup('transferred')).toBe('transferred');
    expect(outcomeGroup('other')).toBe('failed');
    expect(outcomeGroup(null)).toBe('none');
  });

  it('names known end reasons and humanises unknown ones', () => {
    expect(endReasonLabel('tts_failure')).toBe('Voice output failed');
    expect(endReasonLabel('brand_new_reason')).toBe('brand new reason');
    expect(endReasonLabel(null)).toBe('Not recorded');
  });
});

describe('admin formatting', () => {
  it('computes deltas against the previous window', () => {
    expect(delta(150, 100)).toEqual({ pct: 50, direction: 'up' });
    expect(delta(50, 100).direction).toBe('down');
    expect(delta(5, 0)).toEqual({ pct: null, direction: 'up' });
    expect(delta(0, 0)).toEqual({ pct: 0, direction: 'flat' });
  });

  it('formats durations, latencies, money and percentages', () => {
    expect(fmtDuration(45)).toBe('45s');
    expect(fmtDuration(125)).toBe('2m 5s');
    expect(fmtDuration(3720)).toBe('1h 2m');
    expect(fmtMs(null)).toBe('–');
    expect(fmtMs(850)).toBe('850 ms');
    expect(fmtUsd(0.0123)).toBe('$0.0123');
    expect(fmtUsd(12.5)).toBe('$12.50');
    expect(pct(120, 100)).toBe(100);
    expect(pct(5, 0)).toBe(0);
  });

  it('describes times relative to now', () => {
    const now = new Date('2026-12-03T12:00:00Z').getTime();
    expect(fmtRelative('2026-12-03T11:59:50Z', now)).toBe('just now');
    expect(fmtRelative('2026-12-03T11:30:00Z', now)).toBe('30 min ago');
    expect(fmtRelative('2026-12-01T12:00:00Z', now)).toBe('2 d ago');
    expect(fmtRelative('2026-12-05T12:00:00Z', now)).toBe('in 2 d');
    expect(fmtRelative(null, now)).toBe('never');
  });
});
