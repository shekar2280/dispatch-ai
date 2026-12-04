'use client';

import React, { useEffect, useState } from 'react';
import { Empty, ErrorNote, PageHeader, Panel, Pill, RangeControl, Select, Skeleton, Td, Th, Button, cx, inputClass } from '../_components/ui';
import { useAdminCalls, useAdminClinics, type CallRow } from '../_hooks/useAdminQueries';
import { useAdminRange, useSearchParam } from '../_hooks/useAdminRange';
import { fmtDateTime, fmtDuration, fmtMs } from '../_lib/format';
import { END_REASON_LABEL, FLAG_LABEL, OUTCOME_COLOR, endReasonLabel, outcomeGroup, outcomeLabel } from '../_lib/labels';

const PAGE = 50;

const OUTCOME_OPTIONS = [
  { value: '', label: 'Any outcome' },
  { value: 'booking', label: 'Booked' },
  { value: 'inquiry', label: 'Inquiry' },
  { value: 'cancel', label: 'Cancelled' },
  { value: 'transferred', label: 'Transferred' },
  { value: 'emergency', label: 'Emergency' },
  { value: 'other', label: 'Task failed' },
  { value: 'none', label: 'No outcome' },
];

const REASON_OPTIONS = [
  { value: '', label: 'Any end reason' },
  ...Object.entries(END_REASON_LABEL)
    .filter(([k]) => k !== 'unknown')
    .map(([value, label]) => ({ value, label })),
];

function OutcomeCell({ row }: { row: CallRow }) {
  if (row.live) {
    return (
      <span className="inline-flex items-center gap-1.5 text-[13px]">
        <span className="h-2 w-2 rounded-full bg-ink motion-safe:animate-pulse" />
        Live
      </span>
    );
  }
  const group = outcomeGroup(row.outcome);
  return (
    <span className="inline-flex items-center gap-1.5 text-[13px]">
      <span className="h-2 w-2 rounded-[2px]" style={{ background: OUTCOME_COLOR[group] }} />
      {outcomeLabel(row.outcome)}
    </span>
  );
}

export default function CallsPage() {
  const { range, setRange } = useAdminRange('7d');
  const { params, set } = useSearchParam();
  const [page, setPage] = useState(0);
  const [q, setQ] = useState(params.get('q') ?? '');
  const filters = {
    org_id: params.get('org') ?? '',
    outcome: params.get('outcome') ?? '',
    end_reason: params.get('reason') ?? '',
    flagged: params.get('flagged') === '1',
    live: params.get('live') === '1',
    q: params.get('q') ?? '',
  };

  useEffect(() => {
    const t = setTimeout(() => {
      if (q !== (params.get('q') ?? '')) set({ q: q || null });
    }, 300);
    return () => clearTimeout(t);
  }, [q, params, set]);

  useEffect(() => setPage(0), [range, filters.org_id, filters.outcome, filters.end_reason, filters.flagged, filters.live, filters.q]);

  const { data, isLoading, isFetching, error, refetch } = useAdminCalls({
    range,
    org_id: filters.org_id || undefined,
    outcome: filters.outcome || undefined,
    end_reason: filters.end_reason || undefined,
    flagged: filters.flagged || undefined,
    live: filters.live || undefined,
    q: filters.q || undefined,
    limit: PAGE,
    offset: page * PAGE,
  });
  const { data: clinics } = useAdminClinics({ range: '30d', limit: 200 });
  const clinicOptions = [
    { value: '', label: 'All clinics' },
    ...(clinics?.items ?? []).map((c) => ({ value: c.id, label: c.name })).sort((a, b) => a.label.localeCompare(b.label)),
  ];
  const active = Object.entries(filters).some(([, v]) => Boolean(v));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Calls"
        description="Every voice call across clinics. Select a row to see the transcript, per-turn timings and the model requests behind it."
        actions={<RangeControl value={range} onChange={setRange} />}
      />

      <div className="flex flex-wrap items-center gap-2">
        <label>
          <span className="sr-only">Caller phone or call ID</span>
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Caller phone or call ID"
            className={cx(inputClass, 'w-[220px]')}
          />
        </label>
        <Select label="Clinic" value={filters.org_id} onChange={(v) => set({ org: v || null })} options={clinicOptions} />
        <Select label="Outcome" value={filters.outcome} onChange={(v) => set({ outcome: v || null })} options={OUTCOME_OPTIONS} />
        <Select label="End reason" value={filters.end_reason} onChange={(v) => set({ reason: v || null })} options={REASON_OPTIONS} />
        <label className="inline-flex h-8 cursor-pointer items-center gap-2 rounded-lg border border-[#E2DDD3] px-2.5 text-[13px]">
          <input type="checkbox" checked={filters.flagged} onChange={(e) => set({ flagged: e.target.checked ? '1' : null })} className="accent-[#1A1A17]" />
          Flagged only
        </label>
        <label className="inline-flex h-8 cursor-pointer items-center gap-2 rounded-lg border border-[#E2DDD3] px-2.5 text-[13px]">
          <input type="checkbox" checked={filters.live} onChange={(e) => set({ live: e.target.checked ? '1' : null })} className="accent-[#1A1A17]" />
          Live now
        </label>
        {active && (
          <Button
            variant="ghost"
            onClick={() => {
              setQ('');
              set({ org: null, outcome: null, reason: null, flagged: null, live: null, q: null });
            }}
          >
            Clear filters
          </Button>
        )}
      </div>

      {error && <ErrorNote error={error} onRetry={() => refetch()} />}

      <Panel bodyClassName="p-0">
        {isLoading ? (
          <div className="space-y-2 p-5">
            {Array.from({ length: 8 }).map((_, i) => (
              <Skeleton key={i} className="h-8" />
            ))}
          </div>
        ) : !data?.items.length ? (
          <div className="p-5">
            <Empty
              title={active ? 'No calls match these filters' : 'No calls in this window'}
              body={active ? 'Loosen a filter or pick a longer range.' : 'Try 30 days, or check System health if calls should be coming in.'}
            />
          </div>
        ) : (
          <div className={cx('overflow-x-auto transition-opacity', isFetching && 'opacity-70')}>
            <table className="w-full">
              <thead>
                <tr className="border-b border-[#EFECE6]">
                  <Th className="pl-5">Started</Th>
                  <Th>Clinic</Th>
                  <Th>Caller</Th>
                  <Th>Outcome</Th>
                  <Th>Ended because</Th>
                  <Th className="text-right">Duration</Th>
                  <Th className="text-right">Slowest turn</Th>
                  <Th className="pr-5">Flags</Th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((row) => (
                  <tr
                    key={row.id}
                    onClick={() => set({ call: row.id })}
                    className="cursor-pointer border-b border-[#F4F1EB] last:border-0 hover:bg-[#FAF9F6]"
                  >
                    <Td className="pl-5 text-neutral-600">
                      <button type="button" onClick={() => set({ call: row.id })} className="text-left hover:underline focus:underline">
                        {fmtDateTime(row.started_at)}
                      </button>
                    </Td>
                    <Td className="max-w-[200px] truncate">{row.org_name}</Td>
                    <Td className="font-mono text-[12.5px]">
                      {row.caller_phone}
                      {row.channel === 'web' && <span className="ml-1 font-sans text-[11.5px] text-neutral-400">web</span>}
                    </Td>
                    <Td>
                      <OutcomeCell row={row} />
                    </Td>
                    <Td className="text-neutral-600">{row.live ? '–' : endReasonLabel(row.end_reason)}</Td>
                    <Td className="text-right tabular-nums">{fmtDuration(row.duration_seconds)}</Td>
                    <Td className={cx('text-right tabular-nums', (row.worst_turn_ms ?? 0) > 2200 && 'font-medium text-[#9E3128]')}>
                      {fmtMs(row.worst_turn_ms)}
                    </Td>
                    <Td className="pr-5">
                      <div className="flex gap-1">
                        {row.flags.slice(0, 2).map((f) => (
                          <Pill key={f} tone={f === 'system_failure' || f === 'task_failed' ? 'bad' : 'warn'}>
                            {FLAG_LABEL[f] ?? f}
                          </Pill>
                        ))}
                        {row.flags.length > 2 && <Pill>+{row.flags.length - 2}</Pill>}
                      </div>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && data.total > PAGE && (
          <div className="flex items-center justify-between border-t border-[#EFECE6] px-5 py-3 text-[12.5px] text-neutral-600">
            <span className="tabular-nums">
              {page * PAGE + 1} to {Math.min(data.total, (page + 1) * PAGE)} of {data.total}
            </span>
            <div className="flex gap-2">
              <Button size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
                Previous
              </Button>
              <Button size="sm" disabled={(page + 1) * PAGE >= data.total} onClick={() => setPage((p) => p + 1)}>
                Next
              </Button>
            </div>
          </div>
        )}
      </Panel>
    </div>
  );
}
