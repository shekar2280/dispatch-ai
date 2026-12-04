'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { WarningCircle } from '@phosphor-icons/react';
import { Button, Empty, ErrorNote, Meter, PageHeader, Panel, Pill, RangeControl, Select, Skeleton, Td, Th, cx, inputClass } from '../_components/ui';
import { useAdminClinics, useClinicFunnel, type Funnel } from '../_hooks/useAdminQueries';
import { useAdminRange, useSearchParam } from '../_hooks/useAdminRange';
import { fmtCount, fmtRelative } from '../_lib/format';
import { FUNNEL_LABEL, STATE_META } from '../_lib/labels';

const STATES = ['active', 'quiet', 'setting_up', 'dormant', 'deleting'] as const;

function FunnelPanel({ funnel }: { funnel: Funnel }) {
  const [open, setOpen] = useState<string | null>(null);
  const top = funnel.steps[0]?.count ?? 0;
  if (!top) {
    return <Empty title="No sign-ups in this window" body="Pick 30 days to see more of the onboarding funnel." />;
  }
  return (
    <ol className="space-y-2.5">
      {funnel.steps.map((step, i) => {
        const prev = i === 0 ? step.count : funnel.steps[i - 1].count;
        const width = top ? (step.count / top) * 100 : 0;
        const dropped = prev - step.count;
        return (
          <li key={step.key}>
            <div className="grid grid-cols-[150px_1fr_auto] items-center gap-3">
              <span className="text-[13px] text-ink">{FUNNEL_LABEL[step.key] ?? step.key}</span>
              <div className="h-6 rounded-[4px] bg-[#F4F1EB]">
                <div className="h-full rounded-[4px] bg-ink" style={{ width: `${Math.max(width, step.count ? 1.5 : 0)}%` }} />
              </div>
              <span className="w-[120px] text-right text-[12.5px] tabular-nums text-neutral-600">
                <span className="font-medium text-ink">{step.count}</span>
                {i > 0 && dropped > 0 && (
                  <button
                    type="button"
                    onClick={() => setOpen(open === step.key ? null : step.key)}
                    aria-expanded={open === step.key}
                    className="ml-2 text-[#9E3128] underline-offset-2 hover:underline"
                  >
                    {dropped} stuck
                  </button>
                )}
              </span>
            </div>
            {open === step.key && step.stuck.length > 0 && (
              <ul className="ml-[162px] mt-1.5 flex flex-wrap gap-1.5">
                {step.stuck.map((c) => (
                  <li key={c.id}>
                    <Link href={`/admin/clinics/${c.id}`} className="inline-flex rounded-md border border-[#E2DDD3] px-2 py-0.5 text-[12px] hover:bg-[#F8F6F2]">
                      {c.name}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </li>
        );
      })}
    </ol>
  );
}

export default function ClinicsPage() {
  const { range, setRange } = useAdminRange('30d');
  const { params, set } = useSearchParam();
  const [q, setQ] = useState(params.get('q') ?? '');
  const state = params.get('state') ?? '';
  const plan = params.get('plan') ?? '';
  const attention = params.get('attention') === '1';

  useEffect(() => {
    const t = setTimeout(() => {
      if (q !== (params.get('q') ?? '')) set({ q: q || null });
    }, 250);
    return () => clearTimeout(t);
  }, [q, params, set]);

  const { data, isLoading, error, refetch } = useAdminClinics({
    range,
    q: params.get('q') || undefined,
    state: state || undefined,
    plan: plan || undefined,
    attention: attention || undefined,
    limit: 200,
  });
  const { data: funnel } = useClinicFunnel(range);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Clinics"
        description="Who is live, who is stuck in setup, who is running out of minutes, and who has gone quiet."
        actions={<RangeControl value={range} onChange={setRange} />}
      />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Panel title="Where clinics are" description="Every clinic falls into exactly one state">
          {data ? (
            <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {STATES.map((s) => {
                const meta = STATE_META[s];
                const selected = state === s;
                return (
                  <li key={s}>
                    <button
                      type="button"
                      onClick={() => set({ state: selected ? null : s })}
                      aria-pressed={selected}
                      className={cx(
                        'w-full rounded-xl border px-3 py-2.5 text-left transition-colors',
                        selected ? 'border-ink bg-[#F8F6F2]' : 'border-[#E8E4DC] hover:bg-[#FAF9F6]',
                      )}
                    >
                      <span className="flex items-center justify-between">
                        <Pill tone={meta.tone}>{meta.label}</Pill>
                        <span className="font-display text-[20px] font-semibold tabular-nums">{data.state_counts[s] ?? 0}</span>
                      </span>
                      <span className="mt-1 block text-[11.5px] text-neutral-500">{meta.rule}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <Skeleton className="h-[140px]" />
          )}
        </Panel>
        <Panel title="Onboarding funnel" description={`Clinics that signed up in the last ${range === '24h' ? '24 hours' : range === '7d' ? '7 days' : '30 days'}`}>
          {funnel ? <FunnelPanel funnel={funnel} /> : <Skeleton className="h-[140px]" />}
        </Panel>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <label>
          <span className="sr-only">Search clinics</span>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Clinic name or city" className={cx(inputClass, 'w-[220px]')} />
        </label>
        <Select
          label="Plan"
          value={plan}
          onChange={(v) => set({ plan: v || null })}
          options={[
            { value: '', label: 'Any plan' },
            { value: 'free', label: 'Free' },
            { value: 'starter', label: 'Starter' },
            { value: 'pro', label: 'Pro' },
          ]}
        />
        <label className="inline-flex h-8 cursor-pointer items-center gap-2 rounded-lg border border-[#E2DDD3] px-2.5 text-[13px]">
          <input type="checkbox" checked={attention} onChange={(e) => set({ attention: e.target.checked ? '1' : null })} className="accent-[#1A1A17]" />
          Failing setup checks
        </label>
        {(state || plan || attention || q) && (
          <Button
            variant="ghost"
            onClick={() => {
              setQ('');
              set({ state: null, plan: null, attention: null, q: null });
            }}
          >
            Clear filters
          </Button>
        )}
        {data && <span className="ml-auto text-[12.5px] text-neutral-500">{data.total} clinics</span>}
      </div>

      {error && <ErrorNote error={error} onRetry={() => refetch()} />}

      <Panel bodyClassName="p-0">
        {isLoading ? (
          <div className="space-y-2 p-5">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-9" />
            ))}
          </div>
        ) : !data?.items.length ? (
          <div className="p-5">
            <Empty title="No clinics match" body="Clear a filter to see more clinics." />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-[#EFECE6]">
                  <Th className="pl-5">Clinic</Th>
                  <Th>State</Th>
                  <Th>Plan</Th>
                  <Th className="w-[190px]">Voice minutes</Th>
                  <Th className="text-right">Calls</Th>
                  <Th>Last call</Th>
                  <Th className="pr-5">Last staff sign-in</Th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((c) => {
                  const meta = STATE_META[c.state];
                  const usedMin = Math.floor(c.voice_seconds_used / 60);
                  return (
                    <tr key={c.id} className="border-b border-[#F4F1EB] last:border-0 hover:bg-[#FAF9F6]">
                      <Td className="pl-5">
                        <Link href={`/admin/clinics/${c.id}`} className="font-medium hover:underline">
                          {c.name}
                        </Link>
                        <span className="ml-2 text-[12px] text-neutral-500">{[c.city, c.country_code].filter(Boolean).join(', ')}</span>
                        {c.failing_checks > 0 && (
                          <span className="ml-2 inline-flex items-center gap-0.5 text-[12px] text-[#9E3128]">
                            <WarningCircle size={12} weight="fill" aria-hidden="true" />
                            {c.failing_checks} setup issue{c.failing_checks === 1 ? '' : 's'}
                          </span>
                        )}
                      </Td>
                      <Td>
                        <Pill tone={meta.tone}>{meta.label}</Pill>
                      </Td>
                      <Td className="capitalize text-neutral-700">
                        {c.plan}
                        {c.status !== 'active' && <span className="ml-1 text-[12px] text-neutral-500">({c.status.replace('_', ' ')})</span>}
                      </Td>
                      <Td>
                        <div className="flex items-center gap-2">
                          <Meter used={c.voice_seconds_used} limit={c.voice_minutes * 60} label={`${c.name} voice minutes used`} className="w-20" />
                          <span className="text-[12px] tabular-nums text-neutral-600">
                            {fmtCount(usedMin)} / {fmtCount(c.voice_minutes)}
                          </span>
                        </div>
                      </Td>
                      <Td className="text-right tabular-nums">{fmtCount(c.calls_in_window)}</Td>
                      <Td className="text-neutral-600">{fmtRelative(c.last_call_at)}</Td>
                      <Td className="pr-5 text-neutral-600">{fmtRelative(c.last_sign_in_at)}</Td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
