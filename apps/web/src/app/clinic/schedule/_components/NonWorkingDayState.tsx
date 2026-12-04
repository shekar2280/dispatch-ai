'use client';

import React, { useMemo } from 'react';
import Link from 'next/link';
import { ArrowRight, Calendar, Plus, Settings } from 'lucide-react';
import { formatDateISO } from '../../utils';

interface ClosureDetails {
  id?: string;
  title: string;
  override_type?: string;
  start_date?: string;
  end_date?: string;
  reason?: string;
  emergency_phone?: string;
}

interface NonWorkingDayStateProps {
  selectedDate: string;
  dateLabel: string;
  isToday: boolean;
  closedReason?: string;
  closureDetails?: ClosureDetails | null;
  onJumpToDate: (dateStr: string) => void;
  onManageOverrides: () => void;
}

export function NonWorkingDayState({
  selectedDate,
  dateLabel,
  isToday,
  closedReason,
  closureDetails,
  onJumpToDate,
  onManageOverrides,
}: NonWorkingDayStateProps) {
  const nextOpenDate = useMemo(() => {
    const base = new Date(`${selectedDate}T00:00:00`);
    if (closureDetails?.end_date) {
      const endD = new Date(`${closureDetails.end_date}T00:00:00`);
      endD.setDate(endD.getDate() + 1);
      if (endD.getDay() === 0) endD.setDate(endD.getDate() + 1);
      return formatDateISO(endD);
    }
    base.setDate(base.getDate() + 1);
    if (base.getDay() === 0) {
      base.setDate(base.getDate() + 1);
    }
    return formatDateISO(base);
  }, [selectedDate, closureDetails]);

  const nextOpenDateLabel = useMemo(() => {
    const d = new Date(`${nextOpenDate}T00:00:00`);
    return d.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' });
  }, [nextOpenDate]);

  const heading = closureDetails?.title
    ? closureDetails.title
    : isToday
      ? 'Clinic is closed today'
      : `Clinic is closed on ${dateLabel}`;

  const description =
    closedReason ||
    'No outpatient slots or walk-in queues are scheduled for this day.';

  return (
    <section
      aria-label="Clinic closed"
      className="rounded-2xl border border-ink/[0.1] bg-white shadow-card overflow-hidden"
    >
      <div className="p-8 sm:p-10 flex flex-col items-center text-center max-w-xl mx-auto">
        <h2 className="font-display text-xl font-semibold tracking-[-0.02em] text-ink">
          {heading}
        </h2>
        <p className="mt-2 text-sm text-neutral-500 leading-relaxed">
          {description}
        </p>

        {closureDetails && (
          <div className="mt-4 w-full max-w-md rounded-xl bg-wash/60 border border-ink/[0.08] px-4 py-2.5 text-xs flex flex-wrap items-center justify-between gap-2">
            <span className="text-neutral-500 font-medium">Closure window</span>
            <span className="font-mono font-semibold text-ink">
              {closureDetails.start_date === closureDetails.end_date
                ? closureDetails.start_date
                : `${closureDetails.start_date} → ${closureDetails.end_date}`}
            </span>
            {closureDetails.reason && (
              <p className="w-full text-left text-[11px] text-neutral-500 border-t border-ink/[0.06] pt-1.5 mt-0.5">
                {closureDetails.reason}
              </p>
            )}
          </div>
        )}

        <div className="mt-7 flex flex-wrap items-center justify-center gap-2.5">
          <button
            type="button"
            onClick={() => onJumpToDate(nextOpenDate)}
            className="h-10 px-4 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold inline-flex items-center gap-2 shadow-xs transition-colors cursor-pointer"
          >
            <Calendar className="w-3.5 h-3.5" />
            <span>View {nextOpenDateLabel}</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>

          <button
            type="button"
            onClick={onManageOverrides}
            className="h-10 px-4 rounded-xl border border-ink/[0.14] bg-white hover:bg-wash/60 text-ink text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5 text-neutral-500" />
            <span>Open special shift</span>
          </button>
        </div>

        {!closureDetails && (
          <Link
            href="/clinic/settings?section=opd-schedule"
            className="mt-5 inline-flex items-center gap-1.5 text-xs font-medium text-neutral-500 hover:text-ink transition-colors"
          >
            <Settings className="w-3.5 h-3.5" />
            <span>Configure weekly operating hours in Settings</span>
          </Link>
        )}
      </div>
    </section>
  );
}
