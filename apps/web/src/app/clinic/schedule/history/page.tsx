'use client';

import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useQueryClient } from '@tanstack/react-query';
import {
  ArrowLeft,
  CalendarClock,
  CalendarDays,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Pencil,
  Phone,
  Plus,
  ShieldAlert,
  SlidersHorizontal,
  Trash2,
  X,
} from 'lucide-react';
import { useScheduleHistory } from '../../_hooks/useScheduleHistory';
import { useClinicTimezone } from '../../_hooks/useClinicQueries';
import { useClinicStore } from '../../store';
import { httpClient } from '@/lib/api/httpClient';
import {
  ChangeKind,
  ScheduleChange,
  ScheduleChangeForm,
  dateLabel,
  timeLabel,
} from '../_components/ScheduleChangeForm';

const PAGE_SIZE = 12;

function dayCount(startDate: string, endDate: string): number {
  const start = Date.parse(`${startDate}T12:00:00Z`);
  const end = Date.parse(`${endDate}T12:00:00Z`);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return 1;
  return Math.round((end - start) / 86_400_000) + 1;
}

export default function ScheduleChangesPage() {
  return (
    <Suspense
      fallback={
        <div className="w-full py-12 text-center text-xs text-neutral-500">
          Loading schedule changes…
        </div>
      }
    >
      <ScheduleChanges />
    </Suspense>
  );
}

function ScheduleChanges() {
  const router = useRouter();
  const params = useSearchParams();
  const orgId = useClinicStore((s) => s.orgId);
  const timezone = useClinicTimezone(orgId);
  const today = timezone
    ? new Intl.DateTimeFormat('en-CA', {
        timeZone: timezone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
      }).format(new Date())
    : '';

  const queryClient = useQueryClient();
  const { items, isLoading, isError, refetch } = useScheduleHistory();
  const [editing, setEditing] = useState<ScheduleChange | undefined>();
  const [page, setPage] = useState(1);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sortAsc, setSortAsc] = useState(false);
  const [filterOpen, setFilterOpen] = useState(false);
  const filterRef = useRef<HTMLDivElement>(null);

  const type = params.get('type') || 'all';
  const period = params.get('view') || 'upcoming';
  const action = params.get('action');
  const kind: ChangeKind | null =
    editing?.type ||
    (action === 'leave' || action === 'special_hours' || action === 'emergency_closure'
      ? action
      : null);
  const requestedDate = params.get('date') || '';
  const initialDate =
    /^\d{4}-\d{2}-\d{2}$/.test(requestedDate) &&
    requestedDate >= today &&
    !Number.isNaN(Date.parse(requestedDate))
      ? requestedDate
      : today;

  useEffect(() => {
    if (!filterOpen) return;
    function onPointerDown(e: MouseEvent) {
      if (filterRef.current && !filterRef.current.contains(e.target as Node)) {
        setFilterOpen(false);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') setFilterOpen(false);
    }
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [filterOpen]);

  function navigate(values: Record<string, string | null>) {
    const next = new URLSearchParams(params.toString());
    Object.entries(values).forEach(([key, value]) =>
      value ? next.set(key, value) : next.delete(key),
    );
    router.replace(`/clinic/schedule/history?${next}`, { scroll: false });
    setPage(1);
    setDeleting(null);
    setError('');
  }

  function closeForm() {
    setEditing(undefined);
    navigate({ action: null });
  }

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ['clinic-exceptions', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['clinic'] });
    if (orgId && typeof BroadcastChannel !== 'undefined') {
      const channel = new BroadcastChannel('dispatch_clinic_sync');
      channel.postMessage({ type: 'SYNC', orgId, timestamp: Date.now() });
      channel.close();
    }
  }

  const filtered = useMemo(() => {
    return items
      .filter((i) => {
        if (type === 'leave' && i.type !== 'leave' && i.type !== 'emergency_closure') return false;
        if (type === 'special_hours' && i.type !== 'special_hours') return false;
        if (type === 'emergency_closure' && i.type !== 'emergency_closure') return false;
        if (period === 'upcoming' && i.endDate < today) return false;
        if (period === 'past' && i.endDate >= today) return false;
        return true;
      })
      .sort((a, b) =>
        sortAsc ? a.startDate.localeCompare(b.startDate) : b.startDate.localeCompare(a.startDate),
      );
  }, [items, type, period, today, sortAsc]);

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const current = Math.min(page, pages);
  const visibleItems = filtered.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);

  const activeFilterCount =
    (period !== 'upcoming' ? 1 : 0) + (type !== 'all' ? 1 : 0) + (sortAsc ? 1 : 0);

  async function remove(item: ScheduleChange) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      if (item.isApi) {
        if (!orgId) throw new Error('Connect your clinic to remove this change.');
        await httpClient.delete(`/api/v1/org/me/exceptions/${item.id}`, { orgId });
      } else if (item.type === 'leave') {
        useClinicStore.getState().removeLeave(item.id);
      } else {
        useClinicStore.getState().removeDateOverride(item.id);
      }
      refresh();
      setDeleting(null);
      setMessage(`Removed “${item.title}”. Regular schedule now applies to these dates.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not remove this change. Try again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="w-full space-y-4 pb-12 pt-1 font-sans text-ink">
      <div className="space-y-2">
        <Link
          href="/clinic/schedule"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-500 transition-colors hover:text-neutral-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to schedule
        </Link>

        <header className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <h1 className="ds-page-title">Schedule changes</h1>
            <p className="ds-page-sub">
              Upcoming leaves, closures, and extended opening hours.
            </p>
          </div>
          {!kind && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="ds-btn ds-btn-sm ds-btn-secondary h-9"
                onClick={() => navigate({ action: 'special_hours' })}
              >
                <Clock3 className="h-3.5 w-3.5" />
                Extended Hours
              </button>
              <button
                type="button"
                className="ds-btn ds-btn-sm ds-btn-primary h-9"
                onClick={() => navigate({ action: 'leave' })}
              >
                <Plus className="h-3.5 w-3.5" />
                Leaves
              </button>

              <div className="relative" ref={filterRef}>
                <button
                  type="button"
                  aria-label="Filter schedule changes"
                  aria-expanded={filterOpen}
                  aria-haspopup="dialog"
                  title="Filter & sort"
                  onClick={() => setFilterOpen((o) => !o)}
                  className={`relative flex h-9 w-9 items-center justify-center rounded-xl border transition-colors ${
                    activeFilterCount > 0
                      ? 'border-neutral-900 bg-neutral-900 text-white'
                      : 'border-line bg-white text-neutral-600 hover:bg-neutral-50 hover:text-neutral-900'
                  }`}
                >
                  <SlidersHorizontal className="h-4 w-4" />
                  {activeFilterCount > 0 && (
                    <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-brand-600 px-1 text-[10px] font-bold text-white tabular-nums">
                      {activeFilterCount}
                    </span>
                  )}
                </button>

                {filterOpen && (
                  <div
                    role="dialog"
                    aria-label="Filter schedule changes"
                    className="absolute right-0 z-30 mt-2 w-72 rounded-xl border border-line bg-white p-3.5 shadow-lg"
                  >
                    <div className="mb-3 flex items-center justify-between">
                      <span className="text-xs font-semibold text-neutral-900">
                        Filter & Sort
                      </span>
                      {activeFilterCount > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setSortAsc(false);
                            navigate({ view: null, type: null });
                          }}
                          className="text-[11px] font-medium text-neutral-500 hover:text-neutral-900"
                        >
                          Reset
                        </button>
                      )}
                    </div>

                    <div className="space-y-3">
                      <div>
                        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-neutral-400">
                          Timeframe
                        </p>
                        <div className="grid grid-cols-3 gap-1 rounded-lg bg-neutral-100 p-0.5">
                          {[
                            ['upcoming', 'Upcoming'],
                            ['past', 'Past'],
                            ['all', 'All'],
                          ].map(([val, label]) => (
                            <button
                              key={val}
                              type="button"
                              onClick={() => navigate({ view: val === 'upcoming' ? null : val })}
                              className={`rounded-md py-1 text-[11px] font-medium transition-colors ${
                                period === val
                                  ? 'bg-white text-neutral-950 shadow-2xs'
                                  : 'text-neutral-600 hover:text-neutral-900'
                              }`}
                            >
                              {label}
                            </button>
                          ))}
                        </div>
                      </div>

                      <div>
                        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-neutral-400">
                          Change Type
                        </p>
                        <div className="space-y-1">
                          {[
                            ['all', 'All changes'],
                            ['leave', 'Leaves & Closures'],
                            ['special_hours', 'Extended Hours'],
                          ].map(([val, label]) => (
                            <button
                              key={val}
                              type="button"
                              onClick={() => navigate({ type: val === 'all' ? null : val })}
                              className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition-colors ${
                                type === val
                                  ? 'bg-neutral-900 font-medium text-white'
                                  : 'text-neutral-700 hover:bg-neutral-100'
                              }`}
                            >
                              <span>{label}</span>
                            </button>
                          ))}
                        </div>
                      </div>

                      <div>
                        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-neutral-400">
                          Sort Order
                        </p>
                        <div className="grid grid-cols-2 gap-1 rounded-lg bg-neutral-100 p-0.5">
                          <button
                            type="button"
                            onClick={() => setSortAsc(false)}
                            className={`rounded-md py-1 text-[11px] font-medium transition-colors ${
                              !sortAsc
                                ? 'bg-white text-neutral-950 shadow-2xs'
                                : 'text-neutral-600 hover:text-neutral-900'
                            }`}
                          >
                            Newest first
                          </button>
                          <button
                            type="button"
                            onClick={() => setSortAsc(true)}
                            className={`rounded-md py-1 text-[11px] font-medium transition-colors ${
                              sortAsc
                                ? 'bg-white text-neutral-950 shadow-2xs'
                                : 'text-neutral-600 hover:text-neutral-900'
                            }`}
                          >
                            Oldest first
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </header>
      </div>

      {!kind && (period !== 'upcoming' || type !== 'all') && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-medium text-neutral-400">Showing:</span>
          {period !== 'upcoming' && (
            <span className="inline-flex items-center gap-1 rounded-full border border-neutral-200 bg-white px-2.5 py-0.5 text-[11px] font-medium text-neutral-700">
              {period === 'past' ? 'Past' : 'All dates'}
              <button
                type="button"
                aria-label="Show upcoming only"
                onClick={() => navigate({ view: null })}
                className="text-neutral-400 hover:text-neutral-800"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          )}
          {type !== 'all' && (
            <span className="inline-flex items-center gap-1 rounded-full border border-neutral-200 bg-white px-2.5 py-0.5 text-[11px] font-medium text-neutral-700">
              {type === 'special_hours' ? 'Extended Hours' : 'Leaves & Closures'}
              <button
                type="button"
                aria-label="Clear type filter"
                onClick={() => navigate({ type: null })}
                className="text-neutral-400 hover:text-neutral-800"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          )}
        </div>
      )}

      {message && (
        <div role="status" className="ds-banner ds-banner-success items-center justify-between">
          <div className="flex items-center gap-2.5">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{message}</span>
          </div>
          <button
            type="button"
            aria-label="Dismiss confirmation"
            onClick={() => setMessage('')}
            className="rounded-md p-1 opacity-70 transition-opacity hover:opacity-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {kind ? (
        today && (
          <ScheduleChangeForm
            key={editing?.id || kind}
            kind={kind}
            item={editing}
            initialDate={initialDate}
            today={today}
            timezone={timezone}
            orgId={orgId}
            onCancel={closeForm}
            onSaved={(msg) => {
              refresh();
              setMessage(msg);
              setEditing(undefined);
              navigate({ action: null, type: 'all', view: 'upcoming' });
            }}
          />
        )
      ) : (
        <section className="ds-card overflow-hidden">
          {isLoading || !today ? (
            <div role="status" className="divide-y divide-neutral-100">
              {[0, 1, 2].map((idx) => (
                <div key={idx} className="flex items-center justify-between gap-4 px-4 py-3.5">
                  <div className="flex items-center gap-3">
                    <div className="h-8 w-8 animate-pulse rounded-xl bg-neutral-100" />
                    <div className="space-y-1.5">
                      <div className="h-3.5 w-40 animate-pulse rounded bg-neutral-100" />
                      <div className="h-3 w-28 animate-pulse rounded bg-neutral-100" />
                    </div>
                  </div>
                  <div className="h-5 w-20 animate-pulse rounded-full bg-neutral-100" />
                </div>
              ))}
            </div>
          ) : isError ? (
            <div role="alert" className="p-6 text-center">
              <div className="ds-banner ds-banner-error mx-auto inline-flex items-center gap-2">
                <span>Could not load schedule changes.</span>
                <button
                  type="button"
                  className="font-semibold underline"
                  onClick={() => void refetch()}
                >
                  Try again
                </button>
              </div>
            </div>
          ) : filtered.length === 0 ? (
            <div className="px-6 py-12 text-center">
              <div className="ds-empty-icon mx-auto mb-3">
                <CalendarClock className="h-5 w-5" />
              </div>
              <h2 className="text-sm font-semibold text-neutral-900">
                {period === 'past'
                  ? 'No past schedule changes'
                  : 'No upcoming schedule changes'}
              </h2>
              <p className="mx-auto mt-1 max-w-sm text-xs leading-5 text-neutral-500">
                {period === 'past'
                  ? 'Completed leaves and extended-hour overrides will appear here.'
                  : 'Your regular weekly clinic hours are active. Add leaves or extended hours above when needed.'}
              </p>
            </div>
          ) : (
            <>
              <div className="hidden border-b border-line bg-neutral-50/80 px-4 py-2 text-[11px] font-semibold uppercase tracking-wider text-neutral-400 md:grid md:grid-cols-[minmax(0,1.4fr)_minmax(210px,0.9fr)_110px_80px] md:gap-4">
                <span>Event & Notes</span>
                <span>Dates & Hours</span>
                <span>Status</span>
                <span className="text-right">Actions</span>
              </div>

              <div className="divide-y divide-neutral-100">
                {visibleItems.map((item) => {
                  const special = item.type === 'special_hours';
                  const emergency = item.type === 'emergency_closure';
                  const past = item.endDate < today;
                  const active = item.startDate <= today && !past;
                  const days = dayCount(item.startDate, item.endDate);

                  return (
                    <article
                      key={item.id}
                      className="px-4 py-3 transition-colors hover:bg-neutral-50/70"
                    >
                      <div className="grid gap-3 md:grid-cols-[minmax(0,1.4fr)_minmax(210px,0.9fr)_110px_80px] md:items-center md:gap-4">
                        <div className="flex min-w-0 items-start gap-3">
                          <div
                            className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border ${
                              special
                                ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                                : emergency
                                  ? 'border-rose-200 bg-rose-50 text-rose-700'
                                  : 'border-amber-200 bg-amber-50 text-amber-700'
                            }`}
                          >
                            {special ? (
                              <Clock3 className="h-4 w-4" />
                            ) : emergency ? (
                              <ShieldAlert className="h-4 w-4" />
                            ) : (
                              <CalendarDays className="h-4 w-4" />
                            )}
                          </div>

                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-[11px] font-semibold text-neutral-500">
                                {special
                                  ? 'Extended Hours'
                                  : emergency
                                    ? 'Emergency Closure'
                                    : 'Leave'}
                              </span>
                              <span className="text-neutral-300">·</span>
                              <span className="text-[11px] font-medium text-neutral-400">
                                {days} {days === 1 ? 'day' : 'days'}
                              </span>
                            </div>
                            <h2 className="mt-0.5 break-words text-[13px] font-semibold text-neutral-900">
                              {item.title}
                            </h2>
                            {item.reason && item.reason !== item.title && (
                              <p className="mt-0.5 break-words text-xs text-neutral-500">
                                {item.reason}
                              </p>
                            )}
                            {item.emergencyPhone && (
                              <p className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-neutral-500">
                                <Phone className="h-3 w-3 text-neutral-400" />
                                Urgent line: {item.emergencyPhone}
                              </p>
                            )}
                          </div>
                        </div>

                        <div className="border-l-2 border-neutral-100 pl-3 md:border-l-0 md:pl-0">
                          <p className="text-xs font-semibold text-neutral-800">
                            {dateLabel(item.startDate)}
                            {item.endDate !== item.startDate && (
                              <>
                                <span className="mx-1 text-neutral-400">–</span>
                                {dateLabel(item.endDate)}
                              </>
                            )}
                          </p>
                          {special && item.customHours?.length ? (
                            <div className="mt-1 flex flex-wrap gap-1.5">
                              {item.customHours.map((h, i) => (
                                <span
                                  key={i}
                                  className="inline-flex items-center rounded-md border border-emerald-200/70 bg-emerald-50/70 px-1.5 py-0.5 text-[11px] font-medium tabular-nums text-emerald-900"
                                >
                                  {timeLabel(h.start)} – {timeLabel(h.end)}
                                </span>
                              ))}
                            </div>
                          ) : (
                            <p className="mt-0.5 text-[11px] font-medium text-neutral-500">
                              Closed all day
                            </p>
                          )}
                        </div>

                        <div>
                          <span
                            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                              past
                                ? 'bg-neutral-100 text-neutral-500'
                                : active
                                  ? 'bg-emerald-100 text-emerald-900'
                                  : 'bg-brand-50 text-brand-800'
                            }`}
                          >
                            {active && (
                              <span className="h-1.5 w-1.5 rounded-full bg-emerald-600" />
                            )}
                            {past ? 'Completed' : active ? 'Active today' : 'Upcoming'}
                          </span>
                        </div>

                        <div className="flex items-center gap-1 md:justify-end">
                          {!past ? (
                            <>
                              {item.isApi && (
                                <button
                                  type="button"
                                  disabled={busy}
                                  className="ds-icon-btn h-8 w-8"
                                  aria-label={`Edit ${item.title}`}
                                  title="Edit change"
                                  onClick={() => {
                                    setEditing(item);
                                    setMessage('');
                                    setDeleting(null);
                                  }}
                                >
                                  <Pencil className="h-3.5 w-3.5" />
                                </button>
                              )}
                              <button
                                type="button"
                                disabled={busy}
                                className="ds-icon-btn h-8 w-8 hover:bg-rose-50 hover:text-rose-700"
                                aria-label={`Remove ${item.title}`}
                                title="Remove change"
                                onClick={() => {
                                  setDeleting(item.id);
                                  setError('');
                                }}
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </>
                          ) : (
                            <span className="text-[11px] text-neutral-400">Archived</span>
                          )}
                        </div>
                      </div>

                      {deleting === item.id && (
                        <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50/70 p-3.5 text-rose-950">
                          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                            <div>
                              <h3 className="text-xs font-semibold">
                                Remove this schedule change?
                              </h3>
                              <p className="mt-0.5 text-xs text-rose-800">
                                “{item.title}” will be deleted and regular clinic hours will resume
                                for these dates.
                              </p>
                            </div>
                            <div className="flex shrink-0 items-center gap-2">
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => setDeleting(null)}
                                className="ds-btn ds-btn-sm ds-btn-secondary h-8"
                              >
                                Keep
                              </button>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => void remove(item)}
                                className="ds-btn ds-btn-sm ds-btn-danger h-8"
                              >
                                {busy ? 'Removing…' : 'Remove'}
                              </button>
                            </div>
                          </div>
                          {error && (
                            <p role="alert" className="mt-2 text-xs font-medium text-rose-900">
                              {error}
                            </p>
                          )}
                        </div>
                      )}
                    </article>
                  );
                })}
              </div>
            </>
          )}

          {filtered.length > 0 && (
            <footer className="flex items-center justify-between border-t border-line bg-neutral-50/50 px-4 py-2.5 text-[11px] text-neutral-500">
              <span className="tabular-nums">
                Showing {(current - 1) * PAGE_SIZE + 1}–
                {Math.min(current * PAGE_SIZE, filtered.length)} of {filtered.length} changes
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  aria-label="Previous page"
                  disabled={current === 1}
                  onClick={() => setPage(current - 1)}
                  className="ds-icon-btn h-7 w-7 border border-neutral-200 bg-white disabled:opacity-35"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                </button>
                <span className="min-w-[3rem] text-center font-medium tabular-nums text-neutral-700">
                  {current} / {pages}
                </span>
                <button
                  type="button"
                  aria-label="Next page"
                  disabled={current === pages}
                  onClick={() => setPage(current + 1)}
                  className="ds-icon-btn h-7 w-7 border border-neutral-200 bg-white disabled:opacity-35"
                >
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </footer>
          )}
        </section>
      )}
    </div>
  );
}
