'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { Button, Empty, ErrorNote, PageHeader, Panel, Pill, Select, Skeleton, Td, Th, cx, inputClass } from '../_components/ui';
import { useAudit, useDataOverview, type AdminActionItem } from '../_hooks/useAdminQueries';
import { useSearchParam } from '../_hooks/useAdminRange';
import { fmtDateTime, fmtRelative } from '../_lib/format';
import { ACTION_LABEL } from '../_lib/labels';

const PAGE = 50;

function Change({ item }: { item: AdminActionItem }) {
  const keys = Array.from(new Set([...Object.keys(item.before), ...Object.keys(item.after)]));
  if (!keys.length) return <span className="text-neutral-400">–</span>;
  return (
    <span className="text-[12.5px] text-neutral-700">
      {keys.map((k, i) => (
        <span key={k}>
          {i > 0 && ', '}
          {k.replace(/_/g, ' ')}{' '}
          {k in item.before && <span className="text-neutral-500 line-through">{String(item.before[k])}</span>}
          {k in item.before && k in item.after && ' to '}
          {k in item.after && <span className="font-medium text-ink">{String(item.after[k])}</span>}
        </span>
      ))}
    </span>
  );
}

export default function AuditPage() {
  const { params, set } = useSearchParam();
  const [page, setPage] = useState(0);
  const [actor, setActor] = useState('');
  const action = params.get('action') ?? '';
  const audit = useAudit({ action: action || undefined, actor: actor || undefined, limit: PAGE, offset: page * PAGE });
  const data = useDataOverview('30d');

  return (
    <div className="space-y-6">
      <PageHeader
        title="Audit and data"
        description="Every change made from this console, who can make them, and what customer data is scheduled to be removed."
      />

      <Panel title="Admin actions" bodyClassName="p-0">
        <div className="flex flex-wrap items-center gap-2 px-5 pb-3">
          <Select
            label="Action"
            value={action}
            onChange={(v) => {
              setPage(0);
              set({ action: v || null });
            }}
            options={[{ value: '', label: 'Any action' }, ...Object.entries(ACTION_LABEL).map(([value, label]) => ({ value, label }))]}
          />
          <label>
            <span className="sr-only">Filter by admin email</span>
            <input
              value={actor}
              onChange={(e) => {
                setPage(0);
                setActor(e.target.value);
              }}
              placeholder="Admin email"
              className={cx(inputClass, 'w-[200px]')}
            />
          </label>
        </div>
        {audit.error && (
          <div className="px-5 pb-4">
            <ErrorNote error={audit.error} onRetry={() => audit.refetch()} />
          </div>
        )}
        {audit.isLoading ? (
          <div className="space-y-2 px-5 pb-5">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-8" />
            ))}
          </div>
        ) : !audit.data?.items.length ? (
          <div className="px-5 pb-5">
            <Empty title="No admin actions recorded" body="Granting minutes, changing plans and resetting circuits all appear here." />
          </div>
        ) : (
          <div className="overflow-x-auto border-t border-[#EFECE6]">
            <table className="w-full">
              <thead>
                <tr className="border-b border-[#EFECE6]">
                  <Th className="pl-5">When</Th>
                  <Th>Admin</Th>
                  <Th>Action</Th>
                  <Th>Clinic</Th>
                  <Th>Change</Th>
                  <Th className="pr-5">Reason</Th>
                </tr>
              </thead>
              <tbody>
                {audit.data.items.map((a) => (
                  <tr key={a.id} className="border-b border-[#F4F1EB] align-top last:border-0">
                    <Td className="pl-5 text-neutral-600" >
                      <span title={fmtDateTime(a.created_at)}>{fmtRelative(a.created_at)}</span>
                    </Td>
                    <Td>{a.actor_email}</Td>
                    <Td>{ACTION_LABEL[a.action] ?? a.action}</Td>
                    <Td>
                      {a.org_id ? (
                        <Link href={`/admin/clinics/${a.org_id}`} className="hover:underline">
                          {a.org_name ?? a.org_id.slice(0, 8)}
                        </Link>
                      ) : (
                        <span className="font-mono text-[12px] text-neutral-500">{a.target_id}</span>
                      )}
                    </Td>
                    <Td className="whitespace-normal">
                      <Change item={a} />
                    </Td>
                    <Td className="max-w-[280px] whitespace-normal pr-5 text-neutral-700">{a.reason}</Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {audit.data && audit.data.total > PAGE && (
          <div className="flex items-center justify-between border-t border-[#EFECE6] px-5 py-3 text-[12.5px] text-neutral-600">
            <span className="tabular-nums">
              {page * PAGE + 1} to {Math.min(audit.data.total, (page + 1) * PAGE)} of {audit.data.total}
            </span>
            <div className="flex gap-2">
              <Button size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
                Previous
              </Button>
              <Button size="sm" disabled={(page + 1) * PAGE >= audit.data.total} onClick={() => setPage((p) => p + 1)}>
                Next
              </Button>
            </div>
          </div>
        )}
      </Panel>

      {data.error && <ErrorNote error={data.error} onRetry={() => data.refetch()} />}
      <div className="grid gap-6 xl:grid-cols-3">
        <Panel title="Platform admins" description="People who can open this console">
          {data.data ? (
            <ul className="divide-y divide-[#F2EFEA]">
              {data.data.admins.map((a) => (
                <li key={a.id} className="py-2.5">
                  <p className="text-[13px] font-medium text-ink">{a.full_name}</p>
                  <p className="text-[12px] text-neutral-500">
                    {a.email}, signed in {fmtRelative(a.last_sign_in_at)}
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <Skeleton className="h-24" />
          )}
        </Panel>

        <Panel title="Deletion queue" description="Clinics that asked to delete their account">
          {data.data ? (
            data.data.deletion_queue.length ? (
              <ul className="divide-y divide-[#F2EFEA]">
                {data.data.deletion_queue.map((d) => (
                  <li key={d.org_id} className="flex items-center justify-between gap-3 py-2.5">
                    <div className="min-w-0">
                      <Link href={`/admin/clinics/${d.org_id}`} className="truncate text-[13px] font-medium text-ink hover:underline">
                        {d.org_name}
                      </Link>
                      <p className="text-[12px] text-neutral-500">Requested {fmtRelative(d.deleted_at)}</p>
                    </div>
                    <Pill tone="bad">Purged {fmtRelative(d.purge_after)}</Pill>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[13px] text-neutral-500">No clinics are scheduled for deletion.</p>
            )
          ) : (
            <Skeleton className="h-24" />
          )}
        </Panel>

        <Panel title="Retention" description="Patient call data kept on the platform">
          {data.data ? (
            <dl className="space-y-3 text-[13px]">
              <div className="flex justify-between gap-3">
                <dt className="text-neutral-600">Call recordings kept for</dt>
                <dd className="tabular-nums">{data.data.audio_retention_days} days</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-neutral-600">Transcripts kept for</dt>
                <dd className="tabular-nums">
                  {data.data.transcripts_retention_days ? `${data.data.transcripts_retention_days} days` : 'Until the clinic is deleted'}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-neutral-600">Recordings removed, last 30 days</dt>
                <dd className="tabular-nums">{data.data.recordings_purged_in_window}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-neutral-600">Last retention sweep</dt>
                <dd>
                  {data.data.retention_job?.last_run_at
                    ? `${fmtRelative(data.data.retention_job.last_run_at)}${data.data.retention_job.ok === false ? ', failed' : ''}`
                    : 'Not since this server started'}
                </dd>
              </div>
            </dl>
          ) : (
            <Skeleton className="h-24" />
          )}
        </Panel>
      </div>
    </div>
  );
}
