'use client';

import React from 'react';
import Link from 'next/link';
import { CaretRight, CheckCircle, Info, Warning, WarningOctagon } from '@phosphor-icons/react';
import { Legend, StackedBars, useOutcomeBars } from './_components/charts';
import { Switchboard } from './_components/Switchboard';
import { DeltaBadge, Empty, ErrorNote, PageHeader, Panel, RangeControl, Skeleton, cx } from './_components/ui';
import { useCommandCenter, type AttentionItem, type PulseMetric } from './_hooks/useAdminQueries';
import { useAdminRange, useSearchParam } from './_hooks/useAdminRange';
import { fmtCount, fmtDecimal, fmtRelative } from './_lib/format';
import { OUTCOME_GROUPS, PULSE_LABEL } from './_lib/labels';

const SEVERITY = {
  critical: { icon: WarningOctagon, className: 'text-[#C8433A]', label: 'Critical' },
  warning: { icon: Warning, className: 'text-[#B98A2C]', label: 'Warning' },
  info: { icon: Info, className: 'text-[#3E6FD0]', label: 'Info' },
} as const;

function PulseValue({ metric }: { metric: PulseMetric }) {
  const value =
    metric.unit === 'percent'
      ? `${fmtDecimal(metric.value, 1)}%`
      : metric.unit === 'minutes'
        ? fmtDecimal(metric.value, 1)
        : fmtCount(metric.value);
  return (
    <div className="min-w-0 px-5 py-4">
      <p className="text-[12.5px] text-neutral-500">{PULSE_LABEL[metric.key]?.label ?? metric.key}</p>
      <p className="mt-1.5 font-display text-[26px] font-semibold leading-none tracking-[-0.02em] tabular-nums text-ink">
        {value}
        {metric.unit === 'minutes' && <span className="ml-1 font-sans text-[13px] font-normal text-neutral-500">min</span>}
      </p>
      <div className="mt-2 flex items-center gap-1.5">
        <DeltaBadge value={metric.value} previous={metric.previous} higherIsBetter={PULSE_LABEL[metric.key]?.higherIsBetter ?? true} />
        <span className="text-[11.5px] text-neutral-400">vs previous</span>
      </div>
    </div>
  );
}

function AttentionList({ items }: { items: AttentionItem[] }) {
  if (!items.length) {
    return (
      <div className="flex items-start gap-3 rounded-xl bg-[#F1F7F3] px-4 py-4">
        <CheckCircle size={20} weight="fill" className="mt-0.5 shrink-0 text-[#1F8A5F]" />
        <div>
          <p className="text-[13.5px] font-medium text-ink">Nothing needs you right now</p>
          <p className="mt-0.5 text-[12.5px] text-neutral-600">
            No failed calls, setup gaps, quota warnings, open circuits or new bug reports in this window.
          </p>
        </div>
      </div>
    );
  }
  return (
    <ul className="-mx-2 divide-y divide-[#F2EFEA]">
      {items.map((item, i) => {
        const sev = SEVERITY[item.severity];
        const Icon = sev.icon;
        return (
          <li key={`${item.kind}-${i}`}>
            <Link href={item.href} className="group flex items-start gap-3 rounded-lg px-2 py-2.5 hover:bg-[#F8F6F2]">
              <Icon size={17} weight="fill" className={cx('mt-0.5 shrink-0', sev.className)} aria-label={sev.label} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-medium text-ink">{item.title}</p>
                <p className="truncate text-[12px] text-neutral-500">
                  {item.detail}
                  {item.at ? `, ${fmtRelative(item.at)}` : ''}
                </p>
              </div>
              <CaretRight size={13} className="mt-1 shrink-0 text-neutral-300 group-hover:text-neutral-500" />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export default function CommandCenterPage() {
  const { range, setRange } = useAdminRange('24h');
  const { set } = useSearchParam();
  const { data, isLoading, error, refetch } = useCommandCenter(range);
  const bars = useOutcomeBars(data?.outcomes ?? []);
  const critical = data?.attention.filter((a) => a.severity === 'critical').length ?? 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Command center"
        description="Every call on the platform, what is failing, and which clinics need a hand."
        actions={<RangeControl value={range} onChange={setRange} />}
      />

      {error && <ErrorNote error={error} onRetry={() => refetch()} />}

      <Panel bodyClassName="p-0">
        {isLoading || !data ? (
          <div className="grid grid-cols-2 gap-4 p-5 lg:grid-cols-6">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-2 divide-[#EFECE6] sm:grid-cols-3 sm:divide-x xl:grid-cols-6 [&>*]:border-b [&>*]:border-[#EFECE6] xl:[&>*]:border-b-0">
            {data.pulse.map((m) => (
              <PulseValue key={m.key} metric={m} />
            ))}
          </div>
        )}
      </Panel>

      <Panel
        title="Switchboard"
        description="One mark per call, placed at the moment it started."
        action={
          <Link href={`/admin/calls?range=${range}`} className="text-[12.5px] font-medium text-[#7F5E1C] hover:underline">
            Open call log
          </Link>
        }
      >
        {data ? (
          <Switchboard
            ticks={data.switchboard}
            start={data.window_start}
            end={data.window_end}
            bucket={data.bucket}
            truncated={data.switchboard_truncated}
            onOpen={(id) => set({ call: id })}
          />
        ) : (
          <Skeleton className="h-[150px]" />
        )}
      </Panel>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
        <Panel title="Calls by outcome" description={data?.bucket === 'hour' ? 'Per hour, UTC' : 'Per day, UTC'}>
          {data ? (
            data.switchboard.length ? (
              <div className="space-y-3">
                <Legend series={OUTCOME_GROUPS} />
                <StackedBars
                  data={bars}
                  series={OUTCOME_GROUPS}
                  bucket={data.bucket}
                  format={(v) => fmtCount(v)}
                  label="Calls by outcome over time"
                />
              </div>
            ) : (
              <Empty title="No calls in this window" body="Try a longer range to see how outcomes trend." />
            )
          ) : (
            <Skeleton className="h-[200px]" />
          )}
        </Panel>

        <Panel
          title="Needs attention"
          description={
            data
              ? data.attention.length
                ? `${data.attention.length} item${data.attention.length === 1 ? '' : 's'}${critical ? `, ${critical} critical` : ''}`
                : 'Clear'
              : undefined
          }
          className="xl:row-span-2"
        >
          {data ? <AttentionList items={data.attention} /> : <Skeleton className="h-[280px]" />}
        </Panel>
      </div>
    </div>
  );
}
