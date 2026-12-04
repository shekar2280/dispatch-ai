'use client';

import React, { useMemo, useState } from 'react';
import type { SwitchboardTick } from '../_hooks/useAdminQueries';
import { fmtBucket, fmtDateTime, fmtDuration } from '../_lib/format';
import { OUTCOME_COLOR, OUTCOME_GROUPS, outcomeLabel } from '../_lib/labels';
import { axisMarks, placeTicks } from '../_lib/switchboard';
import { Legend } from './charts';

const HEIGHT = 112;

export function Switchboard({
  ticks,
  start,
  end,
  bucket,
  truncated,
  onOpen,
}: {
  ticks: SwitchboardTick[];
  start: string;
  end: string;
  bucket: 'hour' | 'day';
  truncated: boolean;
  onOpen: (id: string) => void;
}) {
  const placed = useMemo(() => placeTicks(ticks, start, end), [ticks, start, end]);
  const marks = useMemo(() => axisMarks(start, end, bucket), [start, end, bucket]);
  const byId = useMemo(() => new Map(ticks.map((t) => [t.id, t])), [ticks]);
  const [hover, setHover] = useState<string | null>(null);
  const active = hover ? byId.get(hover) : undefined;
  const activePlaced = hover ? placed.find((p) => p.id === hover) : undefined;
  const live = ticks.filter((t) => t.live).length;

  return (
    <section aria-label="Every call in this window" className="min-w-0">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
        <Legend
          series={[
            ...OUTCOME_GROUPS.map((g) => ({ key: g.key, label: g.label, color: g.color })),
          ]}
        />
        <p className="text-[12px] text-neutral-500">
          {ticks.length} call{ticks.length === 1 ? '' : 's'}
          {truncated ? ' (latest shown)' : ''}
          {live ? `, ${live} live now` : ''}. Height shows call length. Select a mark to inspect the call.
        </p>
      </div>
      <div className="relative" style={{ height: HEIGHT + 22 }} onMouseLeave={() => setHover(null)}>
        <div aria-hidden="true" className="absolute inset-x-0 top-0 border-t border-dashed border-[#EFECE6]" />
        <div aria-hidden="true" className="absolute inset-x-0 border-t border-[#DDD8CF]" style={{ top: HEIGHT }} />
        {marks.map((m) => (
          <div key={m.at} aria-hidden="true" className="absolute top-0" style={{ left: `${m.x * 100}%`, height: HEIGHT + 22 }}>
            <div className="h-full border-l border-[#F2EFEA]" style={{ height: HEIGHT }} />
            <span className="absolute left-0 top-[calc(100%-18px)] -translate-x-1/2 whitespace-nowrap text-[11px] text-neutral-400">
              {fmtBucket(m.at, bucket)}
            </span>
          </div>
        ))}
        {placed.length === 0 && (
          <p className="absolute inset-x-0 top-1/3 text-center text-[13px] text-neutral-500">
            No calls in this window. Try a longer range, or check System health if you expected traffic.
          </p>
        )}
        <ul className="absolute inset-x-0 top-0" style={{ height: HEIGHT }}>
          {placed.map((p) => {
            const tick = byId.get(p.id)!;
            const h = Math.max(6, p.height * (HEIGHT - 6));
            return (
              <li key={p.id} className="absolute bottom-0" style={{ left: `${p.x * 100}%`, height: HEIGHT }}>
                <button
                  type="button"
                  onClick={() => onOpen(p.id)}
                  onMouseEnter={() => setHover(p.id)}
                  onFocus={() => setHover(p.id)}
                  onBlur={() => setHover(null)}
                  aria-label={`${tick.org_name}, ${outcomeLabel(tick.live ? null : tick.outcome)}, ${fmtDuration(tick.duration_seconds)}, ${fmtDateTime(tick.started_at)}${tick.live ? ', live' : ''}`}
                  className="group absolute bottom-0 flex w-[9px] -translate-x-1/2 flex-col items-center justify-end focus:outline-none"
                  style={{ height: HEIGHT }}
                >
                  {p.group === 'failed' && (
                    <span className="mb-[2px] h-[5px] w-[5px] rounded-full" style={{ background: OUTCOME_COLOR.failed }} />
                  )}
                  <span
                    className={`block w-[3px] rounded-t-[2px] transition-[width] group-hover:w-[5px] group-focus-visible:w-[5px] group-focus-visible:outline group-focus-visible:outline-2 group-focus-visible:outline-offset-2 group-focus-visible:outline-[#9A7B3F] ${p.live ? 'motion-safe:animate-pulse' : ''}`}
                    style={{
                      height: h,
                      background: p.live ? '#1A1A17' : OUTCOME_COLOR[p.group],
                      opacity: hover && hover !== p.id ? 0.45 : 1,
                    }}
                  />
                </button>
              </li>
            );
          })}
        </ul>
        {active && activePlaced && (
          <div
            role="status"
            className="pointer-events-none absolute z-10 w-max max-w-[260px] -translate-x-1/2 -translate-y-full rounded-lg border border-[#E8E4DC] bg-white px-3 py-2 shadow-pop"
            style={{ left: `clamp(110px, ${activePlaced.x * 100}%, calc(100% - 110px))`, top: -6 }}
          >
            <p className="truncate text-[12.5px] font-medium text-ink">{active.org_name}</p>
            <p className="mt-0.5 text-[12px] text-neutral-600">
              {active.live ? 'Live now' : outcomeLabel(active.outcome)}, {fmtDuration(active.duration_seconds)}
            </p>
            <p className="text-[12px] text-neutral-500">{fmtDateTime(active.started_at)}</p>
            {active.flagged && <p className="mt-0.5 text-[12px] font-medium text-[#9E3128]">Flagged for review</p>}
          </div>
        )}
      </div>
    </section>
  );
}
