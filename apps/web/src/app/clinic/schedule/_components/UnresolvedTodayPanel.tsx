'use client';

import { useEffect, useMemo, useState } from 'react';
import { AlertCircle, CalendarDays, ChevronRight, X } from 'lucide-react';
import { AppointmentItem } from '../../types';
import { ClinicCalendarPopover } from '../../_components/ClinicCalendarPopover';
import {
  useBulkCancelMutation,
  useBulkNoShowMutation,
  useBulkRescheduleMutation,
} from '../../_hooks/useClinicMutations';
import { useClinicSlotsQuery } from '../../_hooks/useClinicQueries';
import { formatTime12h, parseTimeToMinutes } from '../_utils/timeUtils';
import { formatDateISO } from '../../utils';

interface Props {
  appointments: AppointmentItem[];
  selectedDate: string;
  isToday: boolean;
  isEndOfDay: boolean;
  currentTime: Date;
  orgId: string | null;
  doctorId?: string | null;
}

function tomorrowISO(todayISO: string): string {
  const d = new Date(todayISO + 'T00:00:00');
  d.setDate(d.getDate() + 1);
  return formatDateISO(d);
}

function friendlyDate(iso: string): string {
  if (!iso) return '';
  return new Date(iso + 'T12:00:00').toLocaleDateString(undefined, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  });
}

interface RolloverRow {
  id: string;
  selected: boolean;
  mode: 'same_time_tomorrow' | 'custom';
  date: string;
  time: string;
}

function TargetAvailability({
  orgId,
  doctorId,
  date,
  time,
  enabled,
}: {
  orgId: string | null;
  doctorId?: string | null;
  date: string;
  time: string;
  enabled: boolean;
}) {
  const slots = useClinicSlotsQuery(enabled ? orgId : null, enabled ? date : null, doctorId);
  if (!enabled) return null;
  if (slots.isLoading) {
    return <span className="text-[10px] text-neutral-400">Checking…</span>;
  }
  if (slots.isError) {
    return <span className="text-[10px] text-rose-700">Could not check</span>;
  }
  if (slots.data?.is_open === false) {
    return <span className="text-[10px] font-semibold text-rose-700">Clinic closed that day</span>;
  }
  const targetMinutes = parseTimeToMinutes(time);
  const match = (slots.data?.slots || []).find((s) => {
    if (!s.time) return false;
    const slotMinutes = parseTimeToMinutes(s.time);
    return slotMinutes !== null && slotMinutes === targetMinutes;
  });
  if (!match) {
    return <span className="text-[10px] font-semibold text-amber-800">No slot at this time</span>;
  }
  if (!match.available) {
    return <span className="text-[10px] font-semibold text-rose-700">Slot full</span>;
  }
  return <span className="text-[10px] font-semibold text-emerald-800">Available</span>;
}

export function UnresolvedTodayPanel({
  appointments,
  selectedDate,
  isToday,
  isEndOfDay,
  orgId,
  doctorId,
}: Props) {
  const unresolved = useMemo(() => {
    if (!isToday) return [];
    return appointments
      .filter((a) => a.status === 'arrived')
      .sort((a, b) => {
        const mA = parseTimeToMinutes(a.appointment_time) ?? 0;
        const mB = parseTimeToMinutes(b.appointment_time) ?? 0;
        return mA - mB;
      });
  }, [appointments, isToday]);

  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<Record<string, RolloverRow>>({});
  const [calendarOpenFor, setCalendarOpenFor] = useState<string | null>(null);
  const [feedback, setFeedback] = useState('');
  const [error, setError] = useState('');
  const [secondary, setSecondary] = useState<null | 'noshow' | 'cancel'>(null);

  const bulkReschedule = useBulkRescheduleMutation(orgId);
  const bulkNoShow = useBulkNoShowMutation(orgId);
  const bulkCancel = useBulkCancelMutation(orgId);
  const busy = bulkReschedule.isPending || bulkNoShow.isPending || bulkCancel.isPending;

  useEffect(() => {
    if (!open) return;
    const tmrw = tomorrowISO(selectedDate);
    setRows((prev) => {
      const next: Record<string, RolloverRow> = {};
      for (const a of unresolved) {
        next[a.id] = prev[a.id] || {
          id: a.id,
          selected: true,
          mode: 'same_time_tomorrow',
          date: tmrw,
          time: a.appointment_time || '10:00 AM',
        };
      }
      return next;
    });
  }, [open, selectedDate, unresolved]);

  if (!isToday || !isEndOfDay || unresolved.length === 0) return null;

  const selectedIds = Object.values(rows).filter((r) => r.selected).map((r) => r.id);
  const anySelected = selectedIds.length > 0;

  const toggleRow = (id: string) =>
    setRows((prev) => ({ ...prev, [id]: { ...prev[id], selected: !prev[id].selected } }));
  const setMode = (id: string, mode: RolloverRow['mode']) =>
    setRows((prev) => ({ ...prev, [id]: { ...prev[id], mode } }));
  const setDate = (id: string, date: string) =>
    setRows((prev) => ({ ...prev, [id]: { ...prev[id], date } }));
  const setTime = (id: string, time: string) =>
    setRows((prev) => ({ ...prev, [id]: { ...prev[id], time } }));
  const setAllToSameTimeTomorrow = () => {
    const tmrw = tomorrowISO(selectedDate);
    setRows((prev) => {
      const next: Record<string, RolloverRow> = {};
      for (const [id, r] of Object.entries(prev)) {
        const original = unresolved.find((a) => a.id === id)?.appointment_time || r.time;
        next[id] = { ...r, mode: 'same_time_tomorrow', date: tmrw, time: original };
      }
      return next;
    });
  };

  const commit = async () => {
    setError('');
    const items = selectedIds.map((id) => {
      const r = rows[id];
      return { appointmentId: id, new_date: r.date, new_time: r.time };
    });
    if (!items.length) return;
    try {
      const res = await bulkReschedule.mutateAsync({ items });
      const failedIds = new Set(res.results.filter((r) => !r.ok).map((r) => r.appointment_id));
      if (res.failed > 0) {
        setError(
          `${res.failed} could not be rolled over (slot full or conflict). Adjust those rows and retry.`,
        );
        setRows((prev) => {
          const next: Record<string, RolloverRow> = {};
          for (const [id, r] of Object.entries(prev)) {
            next[id] = { ...r, selected: failedIds.has(id) };
          }
          return next;
        });
      } else {
        setFeedback(
          `Rolled over ${res.succeeded} patient${res.succeeded === 1 ? '' : 's'}.`,
        );
        setOpen(false);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rollover failed.');
    }
  };

  const runSecondary = async () => {
    setError('');
    const ids = selectedIds;
    if (!ids.length || !secondary) return;
    try {
      if (secondary === 'noshow') {
        const res = await bulkNoShow.mutateAsync({ appointmentIds: ids });
        setFeedback(`Marked ${res.succeeded} as no-show.`);
      } else {
        const res = await bulkCancel.mutateAsync({
          appointmentIds: ids,
          reason: 'end_of_day_cleanup',
        });
        setFeedback(`Cancelled ${res.succeeded} appointment${res.succeeded === 1 ? '' : 's'}.`);
      }
      setSecondary(null);
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Action failed.');
    }
  };

  return (
    <>
      <section className="rounded-2xl border border-amber-200 bg-amber-50/60 shadow-card">
        <div className="flex flex-wrap items-center justify-between gap-3 p-3.5">
          <div className="flex items-start gap-2.5">
            <div className="mt-0.5 flex h-7 w-7 items-center justify-center rounded-lg bg-amber-100 text-amber-800">
              <AlertCircle className="h-3.5 w-3.5" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-neutral-900">
                End-of-day rollover · {unresolved.length} patient
                {unresolved.length === 1 ? '' : 's'} unresolved
              </h2>
              <p className="mt-0.5 text-xs text-neutral-600">
                Clinic is closing. Roll waiting checked-in patients to another day.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
          >
            Rollover now
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
        {feedback && (
          <div className="flex items-center justify-between gap-3 border-t border-amber-100 bg-emerald-50 px-4 py-2 text-xs text-emerald-900">
            <span>{feedback}</span>
            <button aria-label="Dismiss" onClick={() => setFeedback('')}>
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </section>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4"
          onClick={() => !busy && setOpen(false)}
        >
          <div
            className="w-full max-w-3xl rounded-2xl bg-white p-5 shadow-pop my-8"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold">End-of-day rollover</h3>
                <p className="mt-0.5 text-xs text-neutral-500">
                  Set a new date and time for each patient. Each row is checked against actual slot
                  availability.
                </p>
              </div>
              <button onClick={() => !busy && setOpen(false)} aria-label="Close">
                <X className="h-4 w-4 text-neutral-500" />
              </button>
            </div>

            <div className="mt-4 flex items-center justify-between rounded-xl bg-neutral-50 px-3 py-2">
              <span className="text-[11px] text-neutral-600">
                {selectedIds.length} of {unresolved.length} selected
              </span>
              <button
                type="button"
                onClick={setAllToSameTimeTomorrow}
                className="rounded-lg border border-neutral-300 bg-white px-2.5 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-50"
              >
                All → same time tomorrow
              </button>
            </div>

            <div className="mt-3 max-h-[52vh] space-y-2 overflow-y-auto pr-1">
              {unresolved.map((a) => {
                const r = rows[a.id];
                if (!r) return null;
                return (
                  <div
                    key={a.id}
                    className={`rounded-xl border p-3 ${
                      r.selected ? 'border-neutral-300 bg-white' : 'border-neutral-200 bg-neutral-50 opacity-70'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="flex min-w-0 items-center gap-2.5">
                        <input
                          type="checkbox"
                          checked={r.selected}
                          onChange={() => toggleRow(a.id)}
                        />
                        <span className="text-xs font-semibold text-neutral-900">
                          {a.patient_name}
                        </span>
                        <span className="text-[11px] text-neutral-500">{a.patient_phone}</span>
                        <span className="rounded-full bg-neutral-100 px-2 py-0.5 font-mono text-[10px] text-neutral-700">
                          {a.appointment_time ? formatTime12h(a.appointment_time) : '—'}
                        </span>
                      </label>
                      <TargetAvailability
                        orgId={orgId}
                        doctorId={doctorId}
                        date={r.date}
                        time={r.time}
                        enabled={r.selected}
                      />
                    </div>

                    {r.selected && (
                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setMode(a.id, 'same_time_tomorrow');
                            setDate(a.id, tomorrowISO(selectedDate));
                            setTime(a.id, a.appointment_time || '10:00 AM');
                          }}
                          className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${
                            r.mode === 'same_time_tomorrow'
                              ? 'bg-emerald-900 text-white'
                              : 'border border-neutral-300 bg-white text-neutral-700 hover:bg-neutral-50'
                          }`}
                        >
                          Same time tomorrow
                        </button>
                        <button
                          type="button"
                          onClick={() => setMode(a.id, 'custom')}
                          className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${
                            r.mode === 'custom'
                              ? 'bg-neutral-900 text-white'
                              : 'border border-neutral-300 bg-white text-neutral-700 hover:bg-neutral-50'
                          }`}
                        >
                          Custom date & time
                        </button>

                        {r.mode === 'custom' && (
                          <div className="flex flex-wrap items-center gap-2">
                            <div className="relative">
                              <button
                                type="button"
                                onClick={() =>
                                  setCalendarOpenFor(calendarOpenFor === a.id ? null : a.id)
                                }
                                className="flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-2.5 py-1 text-[11px]"
                              >
                                {friendlyDate(r.date)}
                                <CalendarDays className="h-3 w-3 text-neutral-400" />
                              </button>
                              {calendarOpenFor === a.id && (
                                <ClinicCalendarPopover
                                  selectedDate={r.date}
                                  minDate={formatDateISO(new Date())}
                                  onSelectDate={(d) => {
                                    setDate(a.id, d);
                                    setCalendarOpenFor(null);
                                  }}
                                  onClose={() => setCalendarOpenFor(null)}
                                  align="left"
                                />
                              )}
                            </div>
                            <input
                              value={r.time}
                              onChange={(e) => setTime(a.id, e.target.value)}
                              placeholder="10:00 AM"
                              className="w-24 rounded-lg border border-neutral-300 px-2 py-1 text-[11px]"
                            />
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {error && (
              <div
                role="alert"
                className="mt-3 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
              >
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span className="line-clamp-3 break-words">
                  {error.length > 220 ? "Could not roll over some patients. Try different times, or check the schedule for conflicts." : error}
                </span>
                <button
                  type="button"
                  aria-label="Dismiss"
                  onClick={() => setError('')}
                  className="ml-auto shrink-0 text-rose-700/70 hover:text-rose-800"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={!anySelected || busy}
                  onClick={() => setSecondary('noshow')}
                  className="rounded-xl border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-neutral-800 hover:bg-neutral-50 disabled:opacity-40"
                >
                  Mark no-show
                </button>
                <button
                  type="button"
                  disabled={!anySelected || busy}
                  onClick={() => setSecondary('cancel')}
                  className="rounded-xl border border-rose-200 bg-white px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-40"
                >
                  Cancel
                </button>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => !busy && setOpen(false)}
                  disabled={busy}
                  className="rounded-xl border border-neutral-300 bg-white px-3.5 py-1.5 text-xs font-medium text-neutral-800 hover:bg-neutral-50"
                >
                  Close
                </button>
                <button
                  type="button"
                  onClick={commit}
                  disabled={!anySelected || busy}
                  className="rounded-xl bg-emerald-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
                >
                  {busy ? 'Rolling over…' : `Rollover ${selectedIds.length} patient${selectedIds.length === 1 ? '' : 's'}`}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {secondary && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/40 p-4"
          onClick={() => !busy && setSecondary(null)}
        >
          <div
            className="w-full max-w-sm rounded-2xl bg-white p-5 shadow-pop"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 className="text-sm font-semibold">
              {secondary === 'noshow'
                ? `Mark ${selectedIds.length} as no-show?`
                : `Cancel ${selectedIds.length} appointment${selectedIds.length === 1 ? '' : 's'}?`}
            </h3>
            <p className="mt-2 text-xs text-neutral-600">
              {secondary === 'noshow'
                ? 'Their slot time stays the same so stats reflect what happened.'
                : 'Cancels these appointments. Prefer no-show if the patient simply did not arrive.'}
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setSecondary(null)}
                disabled={busy}
                className="rounded-xl border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium"
              >
                Keep
              </button>
              <button
                type="button"
                onClick={runSecondary}
                disabled={busy}
                className={`rounded-xl px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50 ${
                  secondary === 'cancel' ? 'bg-rose-700 hover:bg-rose-800' : 'bg-neutral-800 hover:bg-neutral-900'
                }`}
              >
                {busy ? 'Working…' : 'Confirm'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
