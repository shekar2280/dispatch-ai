'use client';

import React, { useMemo, useState } from 'react';
import { fmtBucket, fmtMs } from '../_lib/format';
import { cx } from './ui';

export interface Series {
  key: string;
  label: string;
  color: string;
}

export function Legend({ series }: { series: Series[] }) {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1">
      {series.map((s) => (
        <li key={s.key} className="inline-flex items-center gap-1.5 text-[12px] text-neutral-600">
          <span aria-hidden="true" className="h-2.5 w-2.5 rounded-[3px]" style={{ background: s.color }} />
          {s.label}
        </li>
      ))}
    </ul>
  );
}

function niceMax(value: number): number {
  if (value <= 0) return 1;
  const exp = Math.pow(10, Math.floor(Math.log10(value)));
  const n = value / exp;
  const nice = n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10;
  return nice * exp;
}

export function StackedBars({
  data,
  series,
  bucket,
  format,
  height = 168,
  label,
}: {
  data: { at: string; values: Record<string, number> }[];
  series: Series[];
  bucket: 'hour' | 'day';
  format: (v: number) => string;
  height?: number;
  label: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const totals = data.map((d) => series.reduce((sum, s) => sum + (d.values[s.key] ?? 0), 0));
  const max = niceMax(Math.max(0, ...totals));
  const labelEvery = Math.max(1, Math.ceil(data.length / 8));
  const active = hover !== null ? data[hover] : null;

  return (
    <figure aria-label={label} className="relative">
      <div className="relative flex" style={{ height }}>
        <div className="flex w-10 shrink-0 flex-col justify-between pb-0 pr-2 text-right text-[11px] tabular-nums text-neutral-400">
          <span>{format(max)}</span>
          <span>{format(max / 2)}</span>
          <span>0</span>
        </div>
        <div className="relative flex-1">
          <div aria-hidden="true" className="absolute inset-0 flex flex-col justify-between">
            <div className="border-t border-[#EFECE6]" />
            <div className="border-t border-dashed border-[#EFECE6]" />
            <div className="border-t border-[#DDD8CF]" />
          </div>
          <div className="absolute inset-0 flex items-end gap-[2px]" onMouseLeave={() => setHover(null)}>
            {data.map((d, i) => (
              <button
                key={d.at}
                type="button"
                onMouseEnter={() => setHover(i)}
                onFocus={() => setHover(i)}
                onBlur={() => setHover(null)}
                aria-label={`${fmtBucket(d.at, bucket)}: ${series.map((s) => `${s.label} ${format(d.values[s.key] ?? 0)}`).join(', ')}`}
                className={cx('flex h-full min-w-0 flex-1 flex-col-reverse gap-[2px] rounded-t-[3px] focus:outline-none', hover === i && 'bg-[#F4F1EB]')}
              >
                {series.map((s) => {
                  const v = d.values[s.key] ?? 0;
                  if (!v) return null;
                  return (
                    <span
                      key={s.key}
                      className="block w-full first:rounded-b-none last:rounded-t-[3px]"
                      style={{ height: `${(v / max) * 100}%`, background: s.color, minHeight: 2 }}
                    />
                  );
                })}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="ml-10 mt-1.5 flex gap-[2px] text-[11px] text-neutral-400">
        {data.map((d, i) => (
          <span key={d.at} className="min-w-0 flex-1 overflow-visible whitespace-nowrap">
            {i % labelEvery === 0 ? fmtBucket(d.at, bucket) : ''}
          </span>
        ))}
      </div>
      {active && hover !== null && (
        <div
          role="status"
          className="pointer-events-none absolute top-0 z-10 min-w-[160px] -translate-x-1/2 rounded-lg border border-[#E8E4DC] bg-white px-3 py-2 shadow-pop"
          style={{ left: `calc(2.5rem + ${((hover + 0.5) / data.length) * 100}% * (1 - 2.5rem / 100%))` }}
        >
          <p className="text-[12px] font-medium text-ink">{fmtBucket(active.at, bucket)}</p>
          <ul className="mt-1 space-y-0.5">
            {series.map((s) => (
              <li key={s.key} className="flex items-center justify-between gap-4 text-[12px] text-neutral-600">
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-[2px]" style={{ background: s.color }} />
                  {s.label}
                </span>
                <span className="tabular-nums text-ink">{format(active.values[s.key] ?? 0)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </figure>
  );
}

export function LatencyChart({
  points,
  target,
  bucket,
  height = 180,
}: {
  points: { at: string; p50: number | null; p95: number | null; samples: number }[];
  target: number;
  bucket: 'hour' | 'day';
  height?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const width = 640;
  const pad = { l: 44, r: 8, t: 8, b: 22 };
  const max = niceMax(Math.max(target * 1.2, ...points.map((p) => p.p95 ?? 0)));
  const x = (i: number) => pad.l + (points.length <= 1 ? 0.5 : i / (points.length - 1)) * (width - pad.l - pad.r);
  const y = (v: number) => pad.t + (1 - v / max) * (height - pad.t - pad.b);

  const path = (key: 'p50' | 'p95') => {
    let d = '';
    let pen = false;
    points.forEach((p, i) => {
      const v = p[key];
      if (v === null) {
        pen = false;
        return;
      }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  };
  const labelEvery = Math.max(1, Math.ceil(points.length / 7));
  const active = hover !== null ? points[hover] : null;

  return (
    <figure className="relative" aria-label="Total response latency over time">
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-hidden="true">
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={pad.l} x2={width - pad.r} y1={y(max * f)} y2={y(max * f)} stroke={f === 0 ? '#DDD8CF' : '#EFECE6'} />
            <text x={pad.l - 6} y={y(max * f) + 4} textAnchor="end" className="fill-neutral-400 text-[11px] tabular-nums">
              {fmtMs(max * f)}
            </text>
          </g>
        ))}
        <line x1={pad.l} x2={width - pad.r} y1={y(target)} y2={y(target)} stroke="#9A7B3F" strokeDasharray="4 4" />
        <text x={width - pad.r} y={y(target) - 5} textAnchor="end" className="fill-[#7F5E1C] text-[11px]">
          Target {fmtMs(target)}
        </text>
        <path d={path('p95')} fill="none" stroke="#3E6FD0" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        <path d={path('p50')} fill="none" stroke="#1A1A17" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {points.map((p, i) =>
          i % labelEvery === 0 ? (
            <text key={p.at} x={x(i)} y={height - 6} textAnchor="middle" className="fill-neutral-400 text-[11px]">
              {fmtBucket(p.at, bucket)}
            </text>
          ) : null,
        )}
        {active && hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={height - pad.b} stroke="#C9C3B8" />
            {active.p95 !== null && <circle cx={x(hover)} cy={y(active.p95)} r={4} fill="#3E6FD0" stroke="#fff" strokeWidth={2} />}
            {active.p50 !== null && <circle cx={x(hover)} cy={y(active.p50)} r={4} fill="#1A1A17" stroke="#fff" strokeWidth={2} />}
          </g>
        )}
      </svg>
      <div className="absolute inset-0 flex" style={{ paddingLeft: `${(pad.l / width) * 100}%`, paddingRight: `${(pad.r / width) * 100}%` }} onMouseLeave={() => setHover(null)}>
        {points.map((p, i) => (
          <div key={p.at} className="h-full flex-1" onMouseEnter={() => setHover(i)} />
        ))}
      </div>
      {active && hover !== null && (
        <div
          role="status"
          className="pointer-events-none absolute top-0 z-10 -translate-x-1/2 rounded-lg border border-[#E8E4DC] bg-white px-3 py-2 text-[12px] shadow-pop"
          style={{ left: `${(x(hover) / width) * 100}%` }}
        >
          <p className="font-medium text-ink">{fmtBucket(active.at, bucket)}</p>
          <p className="mt-0.5 text-neutral-600">
            p50 <span className="tabular-nums text-ink">{fmtMs(active.p50)}</span>
          </p>
          <p className="text-neutral-600">
            p95 <span className="tabular-nums text-ink">{fmtMs(active.p95)}</span>
          </p>
          <p className="text-neutral-500">{active.samples} turns</p>
        </div>
      )}
    </figure>
  );
}

export function useOutcomeBars(
  outcomes: { at: string; booking: number; inquiry: number; cancel: number; emergency: number; transferred: number; failed: number; no_outcome: number }[],
) {
  return useMemo(
    () =>
      outcomes.map((o) => ({
        at: o.at,
        values: {
          booked: o.booking,
          handled: o.inquiry + o.cancel + o.emergency,
          transferred: o.transferred,
          failed: o.failed,
          none: o.no_outcome,
        },
      })),
    [outcomes],
  );
}
