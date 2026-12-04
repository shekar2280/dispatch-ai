'use client';

import React, { useState } from 'react';
import { CheckCircle, XCircle } from '@phosphor-icons/react';
import { Button, Dot, ErrorNote, Meter, PageHeader, Panel, Pill, ReasonDialog, Skeleton, Td, Th, cx } from '../_components/ui';
import { useResetCircuit, useSystemHealth } from '../_hooks/useAdminQueries';
import { fmtCount, fmtDuration, fmtRelative } from '../_lib/format';
import { DEPENDENCY_LABEL, JOB_LABEL, endReasonLabel } from '../_lib/labels';

const STATUS_COPY = {
  ok: { title: 'All systems normal', tone: 'good' as const },
  degraded: { title: 'Running with issues', tone: 'warn' as const },
  down: { title: 'Voice calls are affected', tone: 'bad' as const },
};

function every(seconds: number) {
  if (seconds < 120) return `every ${seconds}s`;
  if (seconds < 7200) return `every ${Math.round(seconds / 60)} min`;
  return `every ${Math.round(seconds / 3600)} h`;
}

export default function HealthPage() {
  const { data, isLoading, error, refetch, dataUpdatedAt } = useSystemHealth(10_000);
  const reset = useResetCircuit();
  const [resetKey, setResetKey] = useState<string | null>(null);

  if (error) return <ErrorNote error={error} onRetry={() => refetch()} />;
  if (isLoading || !data) return <Skeleton className="h-[480px]" />;

  const copy = STATUS_COPY[data.status];
  const rejections = Object.entries(data.admission_rejections).filter(([, n]) => n > 0);

  return (
    <div className="space-y-6">
      <PageHeader
        title="System health"
        description="Dependencies, provider circuits, call capacity and background jobs. Refreshes every 10 seconds."
        actions={<span className="text-[12.5px] text-neutral-500">Checked {fmtRelative(new Date(dataUpdatedAt).toISOString())}</span>}
      />

      <section
        className={cx(
          'rounded-[14px] border px-5 py-4',
          data.status === 'ok' ? 'border-[#CFE6D8] bg-[#F1F7F3]' : data.status === 'degraded' ? 'border-[#EADBB9] bg-[#FBF6EA]' : 'border-[#EBC9C3] bg-[#FBF1EF]',
        )}
      >
        <div className="flex items-center gap-2.5">
          <Dot tone={copy.tone} pulse={data.status !== 'ok'} />
          <h2 className="text-[15px] font-semibold text-ink">{copy.title}</h2>
        </div>
        {data.reasons.length > 0 && (
          <ul className="mt-2 list-disc space-y-0.5 pl-9 text-[13px] text-neutral-700">
            {data.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        )}
      </section>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel title="Dependencies">
          <ul className="divide-y divide-[#F2EFEA]">
            {data.dependencies.map((d) => (
              <li key={d.key} className="flex items-center justify-between gap-3 py-2.5">
                <span className="flex items-center gap-2.5 text-[13.5px] text-ink">
                  {d.ok ? (
                    <CheckCircle size={17} weight="fill" className="text-[#1F8A5F]" aria-label="OK" />
                  ) : (
                    <XCircle size={17} weight="fill" className="text-[#C8433A]" aria-label="Problem" />
                  )}
                  {DEPENDENCY_LABEL[d.key] ?? d.key}
                </span>
                <span className="text-right text-[12.5px] text-neutral-500">
                  {d.detail}
                  {d.latency_ms !== undefined && d.latency_ms !== null ? ` · ${d.latency_ms} ms` : ''}
                  {d.error_type ? ` (${d.error_type})` : ''}
                </span>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel title="Call capacity">
          <dl className="space-y-4">
            <div>
              <div className="flex items-baseline justify-between text-[13px]">
                <dt className="text-neutral-700">Calls on the line now</dt>
                <dd className="tabular-nums">
                  {fmtCount(data.capacity.live_calls)} <span className="text-neutral-500">of {fmtCount(data.capacity.max_concurrent_global)}</span>
                </dd>
              </div>
              <Meter used={data.capacity.live_calls} limit={data.capacity.max_concurrent_global} label="Concurrent calls" className="mt-1.5" />
              <p className="mt-1 text-[11.5px] text-neutral-500">Per-clinic limit is {data.max_concurrent_per_org} at once.</p>
            </div>
            <div>
              <div className="flex items-baseline justify-between text-[13px]">
                <dt className="text-neutral-700">Voice time used today (UTC)</dt>
                <dd className="tabular-nums">
                  {fmtDuration(data.capacity.seconds_today)} <span className="text-neutral-500">of {fmtDuration(data.capacity.daily_seconds_cap)}</span>
                </dd>
              </div>
              <Meter used={data.capacity.seconds_today} limit={data.capacity.daily_seconds_cap} label="Daily voice capacity" className="mt-1.5" />
              <p className="mt-1 text-[11.5px] text-neutral-500">New calls are refused once the platform daily cap is reached.</p>
            </div>
            <div className="flex items-center justify-between text-[13px]">
              <dt className="text-neutral-700">Voice kill switch</dt>
              <dd>{data.capacity.voice_enabled ? <Pill tone="good">Calls allowed</Pill> : <Pill tone="bad">Calls switched off</Pill>}</dd>
            </div>
            <div>
              <dt className="text-[13px] text-neutral-700">Refused calls (last 24h)</dt>
              <dd className="mt-1.5">
                {rejections.length ? (
                  <ul className="flex flex-wrap gap-1.5">
                    {rejections.map(([reason, n]) => (
                      <li key={reason}>
                        <Pill tone="warn">
                          {endReasonLabel(reason)}: {n}
                        </Pill>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <span className="text-[12.5px] text-neutral-500">None</span>
                )}
              </dd>
            </div>
          </dl>
        </Panel>
      </div>

      <Panel title="Provider circuits" description="A circuit opens after repeated provider errors and routes calls to the next model in the chain." bodyClassName="p-0">
        <table className="w-full">
          <thead>
            <tr className="border-b border-[#EFECE6]">
              <Th className="pl-5">Provider</Th>
              <Th>State</Th>
              <Th className="text-right">Recent failures</Th>
              <Th>Retries in</Th>
              <Th className="pr-5 text-right">Action</Th>
            </tr>
          </thead>
          <tbody>
            {data.circuits.map((c) => (
              <tr key={c.key} className="border-b border-[#F4F1EB] last:border-0">
                <Td className="pl-5 font-mono text-[12.5px]">{c.key}</Td>
                <Td>
                  {c.state === 'closed' ? (
                    <Pill tone="good">Healthy</Pill>
                  ) : c.state === 'half_open' ? (
                    <Pill tone="warn">Testing recovery</Pill>
                  ) : (
                    <Pill tone="bad">Open, skipped</Pill>
                  )}
                </Td>
                <Td className="text-right tabular-nums">{c.failure_count}</Td>
                <Td className="text-neutral-600">{c.retry_after ? fmtDuration(c.retry_after) : '–'}</Td>
                <Td className="pr-5 text-right">
                  {c.state !== 'closed' && (
                    <Button size="sm" onClick={() => setResetKey(c.key)}>
                      Reset circuit
                    </Button>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>

      <Panel title="Background jobs" description="Turns red when a job misses twice its interval or its last run failed." bodyClassName="p-0">
        <table className="w-full">
          <thead>
            <tr className="border-b border-[#EFECE6]">
              <Th className="pl-5">Job</Th>
              <Th>Schedule</Th>
              <Th>Last run</Th>
              <Th>Result</Th>
              <Th className="pr-5 text-right">Items</Th>
            </tr>
          </thead>
          <tbody>
            {data.jobs.map((j) => (
              <tr key={j.name} className="border-b border-[#F4F1EB] last:border-0">
                <Td className="pl-5">{JOB_LABEL[j.name] ?? j.name}</Td>
                <Td className="text-neutral-600">{every(j.interval_seconds)}</Td>
                <Td className="text-neutral-600">{j.last_run_at ? fmtRelative(j.last_run_at) : 'Not since this server started'}</Td>
                <Td>
                  {j.overdue ? (
                    <Pill tone="bad">Overdue</Pill>
                  ) : j.ok === false ? (
                    <Pill tone="bad">Failed: {j.error}</Pill>
                  ) : j.ok ? (
                    <Pill tone="good">OK{j.duration_ms !== null ? `, ${j.duration_ms} ms` : ''}</Pill>
                  ) : (
                    <Pill>Waiting for first run</Pill>
                  )}
                </Td>
                <Td className="pr-5 text-right tabular-nums">{j.processed ?? '–'}</Td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>

      <Panel title="Database pool">
        <dl className="flex flex-wrap gap-x-8 gap-y-2 text-[13px]">
          {Object.entries(data.database_pool).map(([k, v]) => (
            <div key={k}>
              <dt className="text-[12px] text-neutral-500">{k.replace(/_/g, ' ')}</dt>
              <dd className="tabular-nums">{String(v)}</dd>
            </div>
          ))}
        </dl>
      </Panel>

      <ReasonDialog
        open={Boolean(resetKey)}
        title={`Reset ${resetKey}`}
        description="Closes the circuit so the next call tries this provider again. Use it after the provider has recovered."
        confirmLabel="Reset circuit"
        pending={reset.isPending}
        error={reset.error}
        onCancel={() => setResetKey(null)}
        onConfirm={(reason) => resetKey && reset.mutate({ key: resetKey, reason }, { onSuccess: () => setResetKey(null) })}
      />
    </div>
  );
}
