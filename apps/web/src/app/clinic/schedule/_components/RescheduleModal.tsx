'use client';

import React, { useState, useEffect, useRef } from 'react';
import { X, Calendar, Clock, AlertCircle, Loader2, ArrowRight, ChevronDown } from 'lucide-react';
import { AppointmentItem } from '../../types';
import { useClinicSlotsQuery } from '../../_hooks/useClinicQueries';
import { useRescheduleAppointmentMutation } from '../../_hooks/useClinicMutations';
import { ClinicCalendarPopover } from '../../_components/ClinicCalendarPopover';
import { formatDateISO } from '../../utils';
import { formatTime12h } from '../_utils/timeUtils';

interface RescheduleModalProps {
  isOpen: boolean;
  onClose: () => void;
  appointment: AppointmentItem | null;
  orgId?: string | null;
}

function formatReadableDate(isoDate: string): string {
  const parsed = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return isoDate;
  return parsed.toLocaleDateString('en-US', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  });
}

export function RescheduleModal({
  isOpen,
  onClose,
  appointment,
  orgId,
}: RescheduleModalProps) {
  const tomorrowStr = (() => {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    return formatDateISO(d);
  })();

  const [selectedDate, setSelectedDate] = useState<string>(tomorrowStr);
  const [selectedTime, setSelectedTime] = useState<string>('');
  const [reason, setReason] = useState<string>('');
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isCalendarOpen, setIsCalendarOpen] = useState(false);
  const calendarAnchorRef = useRef<HTMLButtonElement>(null);

  const rescheduleMutation = useRescheduleAppointmentMutation(orgId);
  const {
    data: slotsData,
    isFetching: isSlotsLoading,
    isError: slotsError,
    refetch: retrySlots,
  } = useClinicSlotsQuery(
    orgId,
    isOpen ? selectedDate : null,
    appointment?.doctor_id ?? null,
    isOpen && !rescheduleMutation.isPending,
  );

  useEffect(() => {
    if (isOpen) {
      const d = new Date();
      d.setDate(d.getDate() + 1);
      setSelectedDate(formatDateISO(d));
      setSelectedTime('');
      setReason('');
      setErrorMessage(null);
      setIsCalendarOpen(false);
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (isCalendarOpen) {
          setIsCalendarOpen(false);
        } else if (!rescheduleMutation.isPending) {
          onClose();
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, isCalendarOpen, rescheduleMutation.isPending, onClose]);

  if (!isOpen || !appointment) return null;

  const todayStr = formatDateISO(new Date());
  const availableSlots = (slotsData?.slots || []).filter(
    (s) => s.available && s.status_type === 'AVAILABLE'
  );

  const selectDate = (nextDate: string) => {
    setSelectedDate(nextDate);
    setSelectedTime('');
    setErrorMessage(null);
  };

  const handleConfirm = async () => {
    if (
      !selectedTime ||
      isSlotsLoading ||
      slotsError ||
      !availableSlots.some((slot) => slot.time === selectedTime)
    ) {
      setErrorMessage('Please select a time slot.');
      return;
    }
    setErrorMessage(null);
    try {
      await rescheduleMutation.mutateAsync({
        appointmentId: appointment.id,
        new_date: selectedDate,
        new_time: selectedTime,
        reason: reason.trim() || undefined,
      });
      onClose();
    } catch (err: any) {
      const detail = err?.data?.detail ?? err?.response?.data?.detail;
      const msg =
        typeof detail === 'object' && detail?.message
          ? detail.message
          : detail || 'Failed to reschedule appointment.';
      setErrorMessage(msg);
    }
  };

  const isCustomDate = selectedDate !== todayStr && selectedDate !== tomorrowStr;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-ink/45 backdrop-blur-xs"
      onClick={() => !rescheduleMutation.isPending && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="reschedule-modal-title"
        className="bg-white border border-ink/[0.12] rounded-2xl w-full max-w-lg shadow-pop flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-6 py-4 border-b border-ink/[0.08] flex items-center justify-between bg-wash/40">
          <div className="min-w-0">
            <h2
              id="reschedule-modal-title"
              className="font-display text-base font-semibold tracking-[-0.015em] text-ink"
            >
              Reschedule appointment
            </h2>
            <p className="text-xs text-neutral-500 mt-0.5 truncate">
              Moving visit for{' '}
              <span className="font-semibold text-ink">{appointment.patient_name}</span>
            </p>
          </div>
          <button
            type="button"
            aria-label="Close modal"
            disabled={rescheduleMutation.isPending}
            onClick={onClose}
            className="w-8 h-8 rounded-lg flex items-center justify-center text-neutral-400 hover:text-ink hover:bg-wash transition-colors disabled:opacity-40"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-6 space-y-5 overflow-y-auto max-h-[72vh]">
          {errorMessage && (
            <div
              role="alert"
              className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-start gap-2.5"
            >
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-600 mt-0.5" />
              <span>{errorMessage}</span>
            </div>
          )}

          <div className="px-3.5 py-2.5 rounded-xl bg-wash/60 border border-ink/[0.08] flex items-center justify-between gap-3 text-xs">
            <span className="text-neutral-500 font-medium">Current slot</span>
            <span className="font-semibold text-ink tabular-nums">
              {appointment.appointment_date ? formatReadableDate(appointment.appointment_date) : 'Today'}
              {' · '}
              {appointment.appointment_time ? formatTime12h(appointment.appointment_time) : 'Walk-in Queue'}
            </span>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-ink flex items-center gap-1.5">
                <Calendar className="w-3.5 h-3.5 text-neutral-500" />
                New date
              </label>
              <span className="text-[11px] font-mono text-neutral-500">{selectedDate}</span>
            </div>

            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => selectDate(todayStr)}
                className={`h-9 px-3 rounded-xl border text-xs font-medium transition-all cursor-pointer ${
                  selectedDate === todayStr
                    ? 'border-brand-600 bg-brand-600 text-white shadow-xs'
                    : 'border-ink/[0.12] bg-white text-neutral-700 hover:bg-wash/60 hover:text-ink'
                }`}
              >
                Today
              </button>
              <button
                type="button"
                onClick={() => selectDate(tomorrowStr)}
                className={`h-9 px-3 rounded-xl border text-xs font-medium transition-all cursor-pointer ${
                  selectedDate === tomorrowStr
                    ? 'border-brand-600 bg-brand-600 text-white shadow-xs'
                    : 'border-ink/[0.12] bg-white text-neutral-700 hover:bg-wash/60 hover:text-ink'
                }`}
              >
                Tomorrow
              </button>
              <div className="relative">
                <button
                  ref={calendarAnchorRef}
                  type="button"
                  onClick={() => setIsCalendarOpen((prev) => !prev)}
                  className={`w-full h-9 px-2.5 rounded-xl border text-xs font-medium flex items-center justify-between gap-1.5 transition-all cursor-pointer ${
                    isCustomDate
                      ? 'border-brand-600 bg-brand-600 text-white shadow-xs'
                      : 'border-ink/[0.12] bg-white text-neutral-700 hover:bg-wash/60 hover:text-ink'
                  }`}
                >
                  <span className="truncate">
                    {isCustomDate ? formatReadableDate(selectedDate) : 'Pick date'}
                  </span>
                  <ChevronDown className="w-3.5 h-3.5 shrink-0 opacity-70" />
                </button>
                {isCalendarOpen && (
                  <ClinicCalendarPopover
                    selectedDate={selectedDate}
                    minDate={todayStr}
                    align="right"
                    anchorRef={calendarAnchorRef}
                    onSelectDate={(d) => selectDate(d)}
                    onClose={() => setIsCalendarOpen(false)}
                  />
                )}
              </div>
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-ink flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5 text-neutral-500" />
                Available times
              </label>
              <span className="text-[11px] font-medium text-neutral-500 tabular-nums">
                {isSlotsLoading ? 'Checking…' : `${availableSlots.length} open`}
              </span>
            </div>

            {isSlotsLoading ? (
              <div className="py-8 flex items-center justify-center text-xs text-neutral-500 gap-2 rounded-xl border border-ink/[0.08] bg-wash/30">
                <Loader2 className="w-4 h-4 animate-spin text-neutral-500" />
                Loading available times…
              </div>
            ) : slotsError ? (
              <div
                role="alert"
                className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700 flex items-center justify-between"
              >
                <span>Unable to load available times.</span>
                <button
                  type="button"
                  onClick={() => retrySlots()}
                  className="font-semibold underline cursor-pointer"
                >
                  Retry
                </button>
              </div>
            ) : availableSlots.length === 0 ? (
              <div className="py-6 px-4 text-center text-xs text-neutral-500 bg-wash/40 border border-ink/[0.08] rounded-xl">
                <p className="font-medium text-neutral-700">
                  No open slots on {formatReadableDate(selectedDate)}
                </p>
                <p className="mt-1 text-[11px] text-neutral-500">
                  {slotsData?.is_open === false
                    ? 'Clinic is closed on this day. Use "Pick date" to choose another working day.'
                    : 'All slots are full. Choose another date from the calendar.'}
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-3 sm:grid-cols-4 gap-2 max-h-48 overflow-y-auto pr-1">
                {availableSlots.map((slot) => {
                  const isSelected = selectedTime === slot.time;
                  return (
                    <button
                      key={slot.time}
                      type="button"
                      onClick={() => setSelectedTime(slot.time)}
                      className={`h-9 px-2 rounded-xl text-xs font-semibold tabular-nums transition-all border cursor-pointer ${
                        isSelected
                          ? 'border-brand-600 bg-brand-600 text-white shadow-xs'
                          : 'border-ink/[0.12] bg-white text-ink hover:border-ink/25 hover:bg-wash/50'
                      }`}
                    >
                      {slot.time}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="space-y-1.5">
            <label htmlFor="reschedule-note" className="text-xs font-medium text-neutral-700">
              Reschedule note <span className="text-neutral-400">(optional)</span>
            </label>
            <input
              id="reschedule-note"
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="e.g. Patient requested morning slot"
              className="ds-input h-10"
            />
          </div>
        </div>

        <div className="px-6 py-4 border-t border-ink/[0.08] flex items-center justify-between gap-3 bg-wash/40">
          <div className="text-[11px] text-neutral-500 truncate">
            {selectedTime ? (
              <span>
                New:{' '}
                <span className="font-semibold text-ink">
                  {formatReadableDate(selectedDate)} at {selectedTime}
                </span>
              </span>
            ) : (
              'Select a time slot to continue'
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={rescheduleMutation.isPending}
              onClick={onClose}
              className="px-3.5 h-9 rounded-xl text-xs font-semibold text-neutral-600 hover:bg-wash hover:text-ink transition-colors cursor-pointer disabled:opacity-40"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleConfirm}
              disabled={
                !selectedTime ||
                isSlotsLoading ||
                slotsError ||
                rescheduleMutation.isPending ||
                !availableSlots.some((slot) => slot.time === selectedTime)
              }
              className="px-4 h-9 rounded-xl text-xs font-semibold bg-brand-600 hover:bg-brand-700 text-white flex items-center gap-1.5 transition-all shadow-xs cursor-pointer disabled:opacity-45 disabled:pointer-events-none"
            >
              {rescheduleMutation.isPending ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  Rescheduling…
                </>
              ) : (
                <>
                  Reschedule
                  <ArrowRight className="w-3.5 h-3.5" />
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
