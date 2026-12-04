'use client';

import React from 'react';
import Link from 'next/link';
import { LatencyChart } from '../_components/charts';
import { Empty, ErrorNote, PageHeader, Panel, Pill, RangeControl, Skeleton, Td, Th, cx } from '../_components/ui';
import { useVoiceQuality } from '../_hooks/useAdminQueries';
import { useAdminRange, useSearchParam } from '../_hooks/useAdminRange';
import { fmtCount, fmtDecimal, fmtMs, fmtUsd } from '../_lib/format';
import { STAGE_LABEL, endReasonLabel } from '../_lib/labels';

const RATE_LABEL: Record<string, { label: string; good: 'high' | 'low' }> = {
  booking: { label: 'Booked an appointment', good: 'high' },
  transfer: { label: 'Handed to staff', good: 'low' },
  failed: { label: 'Failed', good: 'low' },
  early_hangup: { label: 'Hung up within 20s with no outcome', good: 'low' },
  emergency: { label: 'Emergency redirected', good: 'low' },
};

export default function VoiceQualityPage() {
  const { range, setRange } = useAdminRange('7d');
  const { set } = useSearchParam();
  const { data, isLoading, error, refetch } = useVoiceQuality(range);
  const total = data?.stages.total_latency_ms;
  const coverage = data && data.calls ? Math.round((data.calls_with_telemetry / data.calls) * 100) : 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Voice quality"
        description="How fast the receptionist answers and whether calls end the way they should. Measured from stored per-turn timings."
        actions={<RangeControl value={range} onChange={setRange} />}
      />
      {error && <ErrorNote error={error} onRetry={() => refetch()} />}
      {isLoading || !data ? (
        <Skeleton className="h-[400px]" />
      ) : data.calls === 0 ? (
        <Empty title="No finished calls in this window" body="Pick a longer range to see latency and outcomes." />
      ) : (
        <>
          {coverage < 100 && (
            <p className="rounded-xl bg-[#F7F5F0] px-4 py-2.5 text-[12.5px] text-neutral-600">
              {data.calls_with_telemetry} of {data.calls} finished calls carry timing data ({coverage}%). Calls that ended before
              the agent reported, or that predate telemetry storage, are left out of latency figures.
            </p>
          )}

          <Panel title="Response time by stage" description="Per caller turn. Target is the budget each stage should stay under." bodyClassName="p-0">
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-[#EFECE6]">
                    <Th className="pl-5">Stage</Th>
                    <Th className="text-right">p50</Th>
                    <Th className="text-right">p95</Th>
                    <Th className="text-right">p99</Th>
                    <Th className="text-right">Target</Th>
                    <Th className="w-[220px]">Turns within target</Th>
                    <Th className="pr-5 text-right">Turns</Th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(data.stages).map(([key, s]) => {
                    const within = s.within_target_pct;
                    return (
                      <tr key={key} className={cx('border-b border-[#F4F1EB] last:border-0', key === 'total_latency_ms' && 'bg-[#FAF9F6] font-medium')}>
                        <Td className="pl-5">{STAGE_LABEL[key] ?? key}</Td>
                        <Td className="text-right tabular-nums">{fmtMs(s.p50)}</Td>
                        <Td className={cx('text-right tabular-nums', s.target_ms !== null && (s.p95 ?? 0) > s.target_ms && 'text-[#9E3128]')}>{fmtMs(s.p95)}</Td>
                        <Td className="text-right tabular-nums">{fmtMs(s.p99)}</Td>
                        <Td className="text-right tabular-nums text-neutral-500">{s.target_ms ? fmtMs(s.target_ms) : '–'}</Td>
                        <Td>
                          {within === null ? (
                            <span className="text-neutral-400">–</span>
                          ) : (
                            <div className="flex items-center gap-2">
                              <div className="h-1.5 w-28 overflow-hidden rounded-full bg-[#EEEBE4]">
                                <div
                                  className="h-full rounded-full"
                                  style={{ width: `${within}%`, background: within >= 90 ? '#1F8A5F' : within >= 70 ? '#B98A2C' : '#C8433A' }}
                                />
                              </div>
                              <span className="tabular-nums">{fmtDecimal(within)}%</span>
                            </div>
                          )}
                        </Td>
                        <Td className="pr-5 text-right tabular-nums text-neutral-500">{fmtCount(s.samples)}</Td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Panel>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
            <Panel
              title="Total response time"
              description={
                <span className="inline-flex flex-wrap items-center gap-3">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-0.5 w-4 bg-ink" /> p50
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-0.5 w-4 bg-[#3E6FD0]" /> p95
                  </span>
                </span>
              }
            >
              {total && total.samples ? (
                <LatencyChart points={data.total_series} target={total.target_ms ?? 1100} bucket={data.bucket} />
              ) : (
                <Empty title="No turn timings in this window" />
              )}
            </Panel>
            <Panel title="How calls ended" description={`${fmtCount(data.calls)} finished calls`}>
              <ul className="space-y-3">
                {Object.entries(RATE_LABEL).map(([key, meta]) => (
                  <li key={key} className="flex items-baseline justify-between gap-3">
                    <span className="text-[13px] text-neutral-700">{meta.label}</span>
                    <span className="font-display text-[18px] font-semibold tabular-nums text-ink">{fmtDecimal(data.rates[key] ?? 0)}%</span>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel title="End reasons" bodyClassName="p-0">
              <table className="w-full">
                <tbody>
                  {data.end_reasons.map((r) => (
                    <tr key={r.reason} className="border-b border-[#F4F1EB] last:border-0">
                      <Td className="pl-5">{endReasonLabel(r.reason)}</Td>
                      <Td>
                        {r.kind === 'system' ? (
                          <Pill tone="bad">System failure</Pill>
                        ) : r.kind === 'conversation' ? (
                          <Pill tone="warn">Conversation issue</Pill>
                        ) : (
                          <Pill>Normal</Pill>
                        )}
                      </Td>
                      <Td className="pr-5 text-right tabular-nums">
                        <Link className="hover:underline" href={`/admin/calls?reason=${encodeURIComponent(r.reason)}&range=${range}`}>
                          {fmtCount(r.count)}
                        </Link>
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
            <Panel title="LLM models" description={`${fmtCount(data.prompt_tokens)} tokens in, ${fmtCount(data.completion_tokens)} out`} bodyClassName="p-0">
              {data.models.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="border-b border-[#EFECE6]">
                        <Th className="pl-5">Model</Th>
                        <Th className="text-right">Requests</Th>
                        <Th className="text-right">Cached</Th>
                        <Th className="text-right">Thinking</Th>
                        <Th className="text-right">Cost</Th>
                        <Th className="text-right">p50</Th>
                        <Th className="text-right">p95</Th>
                        <Th className="pr-5 text-right">Retries</Th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.models.map((m) => (
                        <tr key={`${m.provider}/${m.model}`} className="border-b border-[#F4F1EB] last:border-0">
                          <Td className="pl-5 font-mono text-[12px]">
                            {m.provider}/{m.model}
                          </Td>
                          <Td className="text-right tabular-nums">{fmtCount(m.requests)}</Td>
                          <Td className="text-right tabular-nums">{fmtCount(m.cached_tokens)}</Td>
                          <Td className="text-right tabular-nums">{fmtCount(m.thinking_tokens)}</Td>
                          <Td className="text-right tabular-nums">{fmtUsd(m.actual_usd)}</Td>
                          <Td className="text-right tabular-nums">{fmtMs(m.p50_ms)}</Td>
                          <Td className="text-right tabular-nums">{fmtMs(m.p95_ms)}</Td>
                          <Td className="pr-5 text-right tabular-nums">{fmtCount(m.retries)}</Td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="p-5 text-[13px] text-neutral-500">No model requests recorded in this window.</p>
              )}
            </Panel>
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel title="Languages" description="Calls by final detected/configured language">
              {Object.keys(data.languages ?? {}).length ? (
                <div className="flex flex-wrap gap-2">
                  {Object.entries(data.languages).map(([lang, count]) => (
                    <Pill key={lang} tone="info">
                      {lang}: {fmtCount(count)}
                    </Pill>
                  ))}
                </div>
              ) : (
                <p className="text-[13px] text-neutral-500">No language data in this window.</p>
              )}
            </Panel>
            <Panel title="Quality events" description="Recorded speech, interruption, tool, and fallback events">
              {Object.keys(data.quality_events ?? {}).length ? (
                <div className="flex flex-wrap gap-2">
                  {Object.entries(data.quality_events).map(([ev, count]) => (
                    <Pill key={ev} tone="warn">
                      {ev}: {fmtCount(count)}
                    </Pill>
                  ))}
                </div>
              ) : (
                <p className="text-[13px] text-neutral-500">No quality events recorded in this window.</p>
              )}
            </Panel>
          </div>

          <Panel title="Slowest calls" description="By their slowest single turn" bodyClassName="p-0">
            {data.worst_calls.length ? (
              <table className="w-full">
                <tbody>
                  {data.worst_calls.map((c) => (
                    <tr key={c.id} onClick={() => set({ call: c.id })} className="cursor-pointer border-b border-[#F4F1EB] last:border-0 hover:bg-[#FAF9F6]">
                      <Td className="pl-5">
                        <button type="button" onClick={() => set({ call: c.id })} className="hover:underline">
                          {c.org_name}
                        </button>
                      </Td>
                      <Td className="font-mono text-[12.5px]">{c.caller_phone}</Td>
                      <Td className="text-neutral-600">{endReasonLabel(c.end_reason)}</Td>
                      <Td className="pr-5 text-right font-medium tabular-nums text-[#9E3128]">{fmtMs(c.worst_turn_ms)}</Td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="p-5 text-[13px] text-neutral-500">No timed calls yet.</p>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}
