'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { CallInspector } from '../_components/CallInspector';
import { Button, Empty, ErrorNote, PageHeader, Panel, Pill, Select, Skeleton, inputClass } from '../_components/ui';
import {
  useBulkFeedback,
  useInbox,
  useInboxDetail,
  useReplyFeedback,
  useUpdateFeedback,
  type FeedbackItem,
} from '../_hooks/useAdminQueries';
import { useSearchParam } from '../_hooks/useAdminRange';
import { fmtDateTime } from '../_lib/format';
import { ageInfo, isTypingTarget } from '../_lib/inbox';

const VIEWS = [
  { key: 'needs_reply', label: 'Needs reply' },
  { key: 'new', label: 'New' },
  { key: 'mine', label: 'Mine' },
  { key: 'unassigned', label: 'Unassigned' },
  { key: 'waiting_on_clinic', label: 'Waiting on clinic' },
  { key: 'bugs', label: 'Bugs' },
  { key: 'resolved', label: 'Resolved' },
];

const PRIORITY_TONE: Record<string, 'muted' | 'info' | 'warn' | 'bad'> = {
  low: 'muted',
  normal: 'info',
  high: 'warn',
  urgent: 'bad',
};

function initials(name: string | null | undefined, email: string | null | undefined): string {
  const src = (name || email || '').trim();
  if (!src) return '–';
  const parts = src.split(/\s+/);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return src.slice(0, 2).toUpperCase();
}

export default function InboxPage() {
  const { params, set: setParams } = useSearchParam();
  const view = params.get('view') || 'needs_reply';
  const q = params.get('q') || '';
  const selectedId = params.get('item');

  const [searchInput, setSearchInput] = useState(q);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [composerTab, setComposerTab] = useState<'reply' | 'note'>('reply');
  const [replyBody, setReplyBody] = useState('');
  const [resolveOnReply, setResolveOnReply] = useState(false);
  const [showErrors, setShowErrors] = useState(false);
  const [showShortcuts, setShowShortcuts] = useState(false);
  const composerRef = useRef<HTMLTextAreaElement>(null);

  const listQuery = useInbox({ view, q: q || undefined, limit: 100 });
  const detailQuery = useInboxDetail(selectedId);
  const updateFeedback = useUpdateFeedback();
  const replyFeedback = useReplyFeedback();
  const bulkFeedback = useBulkFeedback();

  const items = useMemo(() => listQuery.data?.items ?? [], [listQuery.data?.items]);

  useEffect(() => {
    if (!selectedId && items.length > 0) {
      setParams({ item: items[0].id });
    }
  }, [items, selectedId, setParams]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (isTypingTarget(e.target)) return;
      if (e.key === '?') {
        e.preventDefault();
        setShowShortcuts((v) => !v);
        return;
      }
      if (!items.length) return;
      const idx = items.findIndex((it) => it.id === selectedId);
      if (e.key === 'j') {
        e.preventDefault();
        const next = items[Math.min(items.length - 1, Math.max(0, idx + 1))];
        if (next) setParams({ item: next.id });
      } else if (e.key === 'k') {
        e.preventDefault();
        const prev = items[Math.max(0, idx - 1)];
        if (prev) setParams({ item: prev.id });
      } else if (e.key === 'r') {
        e.preventDefault();
        setComposerTab('reply');
        composerRef.current?.focus();
      } else if (e.key === 'n') {
        e.preventDefault();
        setComposerTab('note');
        composerRef.current?.focus();
      } else if (e.key === 'e' && selectedId) {
        e.preventDefault();
        updateFeedback.mutate({ id: selectedId, status: 'resolved', reason: 'Keyboard resolve' });
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [items, selectedId, setParams, updateFeedback]);

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleBulkResolve = async () => {
    if (!selectedIds.length) return;
    await bulkFeedback.mutateAsync({ ids: selectedIds, status: 'resolved', reason: 'Bulk resolve from inbox' });
    setSelectedIds([]);
  };

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !replyBody.trim()) return;
    await replyFeedback.mutateAsync({
      id: selectedId,
      body: replyBody.trim(),
      internal: composerTab === 'note',
      resolve: composerTab === 'reply' && resolveOnReply,
    });
    setReplyBody('');
    setResolveOnReply(false);
  };

  const detail = detailQuery.data;
  const ctx = (detail?.item.context ?? {}) as Record<string, unknown>;
  const clientErrors = useMemo(
    () => (Array.isArray(ctx.client_errors) ? (ctx.client_errors as { message?: string; at?: string }[]) : []),
    [ctx.client_errors],
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title="Inbox"
        description="Triage clinic reports, reply directly, and keep internal debugging notes private."
        actions={
          <div className="flex items-center gap-2">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setParams({ q: searchInput.trim() || null });
              }}
              className="flex items-center gap-1.5"
            >
              <input
                className={`${inputClass} w-56`}
                placeholder="Search subject, body, clinic…"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
              />
              <Button type="submit" variant="secondary" size="sm">
                Search
              </Button>
            </form>
            <Button variant="secondary" size="sm" onClick={() => setShowShortcuts((v) => !v)} aria-label="Keyboard shortcuts">
              ?
            </Button>
          </div>
        }
      />

      {showShortcuts && (
        <Panel className="bg-neutral-50/80">
          <div className="flex flex-wrap items-center justify-between gap-3 text-[12.5px]">
            <div className="flex flex-wrap gap-4">
              <span><kbd className="rounded border px-1.5 py-0.5 font-mono">j</kbd>/<kbd className="rounded border px-1.5 py-0.5 font-mono">k</kbd> move</span>
              <span><kbd className="rounded border px-1.5 py-0.5 font-mono">r</kbd> reply</span>
              <span><kbd className="rounded border px-1.5 py-0.5 font-mono">n</kbd> internal note</span>
              <span><kbd className="rounded border px-1.5 py-0.5 font-mono">e</kbd> resolve</span>
            </div>
            <button type="button" onClick={() => setShowShortcuts(false)} className="text-neutral-500 hover:underline">
              Close
            </button>
          </div>
        </Panel>
      )}

      {listQuery.error && <ErrorNote error={listQuery.error} onRetry={() => listQuery.refetch()} />}

      <div className="grid gap-4 lg:grid-cols-[210px_360px_minmax(0,1fr)]">
        <Panel className="h-fit p-2">
          <nav aria-label="Inbox views" className="space-y-1">
            {VIEWS.map((v) => {
              const count = listQuery.data?.counts?.[v.key] ?? 0;
              const active = view === v.key;
              return (
                <button
                  key={v.key}
                  type="button"
                  onClick={() => setParams({ view: v.key, item: null })}
                  className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-[13px] ${
                    active ? 'bg-ink font-medium text-white' : 'text-neutral-700 hover:bg-neutral-100'
                  }`}
                >
                  <span>{v.label}</span>
                  <span className={`tabular-nums text-[12px] ${active ? 'text-white/80' : 'text-neutral-500'}`}>{count}</span>
                </button>
              );
            })}
          </nav>
        </Panel>

        <Panel className="p-0">
          {selectedIds.length > 0 && (
            <div className="flex items-center justify-between border-b border-hairline bg-neutral-50 px-3 py-2 text-[12px]">
              <span>{selectedIds.length} selected</span>
              <Button size="sm" onClick={handleBulkResolve} disabled={bulkFeedback.isPending}>
                Resolve selected
              </Button>
            </div>
          )}
          {listQuery.isLoading ? (
            <div className="p-4">
              <Skeleton className="h-[320px]" />
            </div>
          ) : !items.length ? (
            <div className="p-6">
              <Empty title="Nothing here" body="No reports match this view." />
            </div>
          ) : (
            <ul className="divide-y divide-hairline">
              {items.map((item) => {
                const active = item.id === selectedId;
                const age = ageInfo(item.last_activity_at || item.created_at, item.category, item.status);
                const unread = item.awaiting === 'admin' && item.status !== 'resolved';
                return (
                  <li
                    key={item.id}
                    className={`flex items-start gap-2.5 px-3 py-3 transition hover:bg-neutral-50 ${active ? 'bg-neutral-100/80' : ''}`}
                  >
                    <input
                      type="checkbox"
                      aria-label={`Select ${item.subject || item.id}`}
                      checked={selectedIds.includes(item.id)}
                      onChange={() => toggleSelect(item.id)}
                      className="mt-1"
                    />
                    <button
                      type="button"
                      onClick={() => setParams({ item: item.id })}
                      className="min-w-0 flex-1 text-left"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className={`truncate text-[13px] ${unread ? 'font-semibold text-ink' : 'font-medium text-neutral-800'}`}>
                          {unread && <span className="mr-1.5 inline-block h-2 w-2 rounded-full bg-blue-600" />}
                          {item.subject || item.message.slice(0, 48)}
                        </span>
                        <span className="shrink-0 rounded bg-neutral-100 px-1.5 py-0.5 text-[10.5px] font-medium text-neutral-600">
                          {initials(item.assignee_name, item.assignee_email)}
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11.5px] text-neutral-500">
                        <span className="truncate">{item.org_name || 'Unknown clinic'}</span>
                        <span>·</span>
                        <span className="capitalize">{item.category}</span>
                        <Pill tone={PRIORITY_TONE[item.priority] ?? 'muted'}>{item.priority}</Pill>
                        <Pill tone={age.tone}>{age.label}</Pill>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>

        <Panel>
          {!selectedId ? (
            <Empty title="Select a report" body="Choose an item from the list to inspect its thread and context." />
          ) : detailQuery.isLoading || !detail ? (
            <Skeleton className="h-[420px]" />
          ) : (
            <div className="space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-hairline pb-4">
                <div>
                  <div className="flex items-center gap-2">
                    <Pill tone="info">{detail.item.category}</Pill>
                    <h2 className="text-[17px] font-semibold text-ink">
                      {detail.item.subject || '(No subject)'}
                    </h2>
                  </div>
                  <p className="mt-1 text-[12px] text-neutral-500">
                    Opened {fmtDateTime(detail.item.created_at)} · Awaiting: <span className="font-medium">{detail.item.awaiting}</span>
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Select
                    label="Priority"
                    value={detail.item.priority}
                    onChange={(v) =>
                      updateFeedback.mutate({
                        id: detail.item.id,
                        priority: v as FeedbackItem['priority'],
                        reason: 'Priority updated in inbox',
                      })
                    }
                    options={[
                      { value: 'low', label: 'low' },
                      { value: 'normal', label: 'normal' },
                      { value: 'high', label: 'high' },
                      { value: 'urgent', label: 'urgent' },
                    ]}
                  />
                  <Select
                    label="Status"
                    value={detail.item.status}
                    onChange={(v) =>
                      updateFeedback.mutate({
                        id: detail.item.id,
                        status: v as FeedbackItem['status'],
                        reason: 'Status updated in inbox',
                      })
                    }
                    options={[
                      { value: 'new', label: 'new' },
                      { value: 'open', label: 'open' },
                      { value: 'waiting_on_clinic', label: 'waiting_on_clinic' },
                      { value: 'resolved', label: 'resolved' },
                    ]}
                  />
                </div>
              </div>

              <div className="rounded-lg border border-hairline bg-neutral-50/70 p-3 text-[12.5px]">
                <div className="grid gap-2 sm:grid-cols-2">
                  <div>
                    <span className="text-neutral-500">Sender:</span>{' '}
                    <span className="font-medium">{detail.item.user_name || detail.item.user_email || 'Unknown'}</span>
                    {ctx.role ? ` (${String(ctx.role)})` : ''}
                  </div>
                  <div>
                    <span className="text-neutral-500">Clinic:</span>{' '}
                    {detail.clinic ? (
                      <Link href={`/admin/clinics/${detail.clinic.id}`} className="font-medium hover:underline">
                        {detail.clinic.name} ({detail.clinic.plan} · {detail.clinic.status})
                      </Link>
                    ) : (
                      '–'
                    )}
                  </div>
                  <div>
                    <span className="text-neutral-500">Page:</span>{' '}
                    <span className="font-mono text-[11.5px]">{detail.item.page || String(ctx.url || '–')}</span>
                  </div>
                  <div>
                    <span className="text-neutral-500">App / TZ:</span>{' '}
                    <span className="font-mono text-[11.5px]">
                      {String(ctx.app_version || '–')} · {String(ctx.timezone || '–')}
                    </span>
                  </div>
                </div>
                {detail.call && (
                  <div className="mt-2 border-t border-hairline pt-2">
                    <button
                      type="button"
                      onClick={() => setParams({ call: detail.call!.id })}
                      className="font-medium text-[#7F5E1C] hover:underline"
                    >
                      Linked call: {detail.call.caller_phone} ({detail.call.end_reason || detail.call.outcome || 'inspect'})
                    </button>
                  </div>
                )}
                {clientErrors.length > 0 && (
                  <div className="mt-2 border-t border-hairline pt-2">
                    <button
                      type="button"
                      onClick={() => setShowErrors((v) => !v)}
                      className="text-[12px] font-medium text-neutral-700 hover:underline"
                    >
                      {showErrors ? 'Hide' : 'Show'} {clientErrors.length} recent client error(s)
                    </button>
                    {showErrors && (
                      <ul className="mt-1.5 space-y-1 font-mono text-[11px] text-red-700">
                        {clientErrors.map((err, i) => (
                          <li key={i}>
                            [{err.at || ''}] {err.message}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>

              <div className="space-y-3">
                <div className="rounded-lg border border-hairline bg-white p-3.5">
                  <p className="text-[11.5px] text-neutral-500">
                    {detail.item.user_name || detail.item.user_email || 'Clinic'} · {fmtDateTime(detail.item.created_at)}
                  </p>
                  <p className="mt-1.5 whitespace-pre-wrap text-[13.5px] text-ink">{detail.item.message}</p>
                </div>

                {detail.messages.map((m) => (
                  <div
                    key={m.id}
                    className={`rounded-lg border p-3.5 ${
                      m.internal
                        ? 'border-amber-200 bg-amber-50/70'
                        : m.author_kind === 'admin'
                          ? 'border-blue-200 bg-blue-50/40'
                          : 'border-hairline bg-white'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 text-[11.5px] text-neutral-500">
                      <span>
                        {m.author_name || m.author_kind} · {fmtDateTime(m.created_at)}
                      </span>
                      {m.internal && <Pill tone="warn">Internal note, clinic can&apos;t see this</Pill>}
                    </div>
                    <p className="mt-1.5 whitespace-pre-wrap text-[13.5px] text-ink">{m.body}</p>
                  </div>
                ))}
              </div>

              <form onSubmit={handleSendReply} className="space-y-2.5 border-t border-hairline pt-4">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setComposerTab('reply')}
                    className={`rounded px-2.5 py-1 text-[12.5px] font-medium ${
                      composerTab === 'reply' ? 'bg-ink text-white' : 'bg-neutral-100 text-neutral-700'
                    }`}
                  >
                    Reply to clinic
                  </button>
                  <button
                    type="button"
                    onClick={() => setComposerTab('note')}
                    className={`rounded px-2.5 py-1 text-[12.5px] font-medium ${
                      composerTab === 'note' ? 'bg-amber-600 text-white' : 'bg-neutral-100 text-neutral-700'
                    }`}
                  >
                    Internal note
                  </button>
                </div>
                <textarea
                  ref={composerRef}
                  rows={3}
                  className={`${inputClass} w-full`}
                  placeholder={composerTab === 'note' ? 'Add an internal note (hidden from clinic)…' : 'Write a reply to the clinic…'}
                  value={replyBody}
                  onChange={(e) => setReplyBody(e.target.value)}
                  required
                />
                <div className="flex items-center justify-between">
                  {composerTab === 'reply' ? (
                    <label className="flex items-center gap-2 text-[12px] text-neutral-600">
                      <input
                        type="checkbox"
                        checked={resolveOnReply}
                        onChange={(e) => setResolveOnReply(e.target.checked)}
                      />
                      Also mark resolved
                    </label>
                  ) : (
                    <span className="text-[11.5px] text-amber-800">Only visible to platform admins</span>
                  )}
                  <Button type="submit" size="sm" disabled={replyFeedback.isPending}>
                    {replyFeedback.isPending ? 'Sending…' : composerTab === 'note' ? 'Save note' : 'Send reply'}
                  </Button>
                </div>
              </form>
            </div>
          )}
        </Panel>
      </div>

      <CallInspector />
    </div>
  );
}
