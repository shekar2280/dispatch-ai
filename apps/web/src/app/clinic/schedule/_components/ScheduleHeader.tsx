'use client';

import React from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Calendar,
  CalendarClock,
} from 'lucide-react';
import { ClinicCalendarPopover } from '../../_components/ClinicCalendarPopover';

interface ScheduleHeaderProps {
  isToday: boolean;
  waitingOnlyCount: number;
  inChamberCount: number;
  expectedCount: number;
  dateAppointmentsCount: number;
  selectedDate: string;
  dateLabel: string;
  isCalendarOpen: boolean;
  setIsCalendarOpen: (open: boolean) => void;
  onPrevDay: () => void;
  onNextDay: () => void;
  onSelectDate: (date: string) => void;
  onSelectToday: () => void;
  rolloverCount: number;
  onManageOverrides?: () => void;
}

export function ScheduleHeader({
  isToday,
  waitingOnlyCount,
  inChamberCount,
  expectedCount,
  dateAppointmentsCount,
  selectedDate,
  dateLabel,
  isCalendarOpen,
  setIsCalendarOpen,
  onPrevDay,
  onNextDay,
  onSelectDate,
  onSelectToday,
  rolloverCount,
  onManageOverrides,
}: ScheduleHeaderProps) {
  return (
    <div className="space-y-3">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex items-center gap-4 flex-wrap">
          <div>
            <h1 className="ds-page-title">
              Clinic Schedule
            </h1>
            <p className="ds-page-sub">
              Appointments, check-ins, and consultation queue
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap self-start md:self-center">
          <div className="flex h-9 items-center rounded-xl border border-line bg-white p-0.5 shadow-xs">
            <button
              type="button"
              onClick={onPrevDay}
              className="ds-icon-btn h-8 w-8"
              title="Previous Day"
              aria-label="Previous day"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>

            <div className="relative">
              <button
                type="button"
                onClick={() => setIsCalendarOpen(!isCalendarOpen)}
                aria-haspopup="dialog"
                aria-expanded={isCalendarOpen}
                className="flex h-8 cursor-pointer items-center gap-2 rounded-lg px-2.5 text-[13px] font-semibold text-ink transition-colors hover:bg-neutral-100"
              >
                <Calendar className="w-4 h-4 text-brand-600" />
                <span>{dateLabel}</span>
              </button>
              {isCalendarOpen && (
                <ClinicCalendarPopover
                  selectedDate={selectedDate}
                  onSelectDate={(d) => {
                    onSelectDate(d);
                    setIsCalendarOpen(false);
                  }}
                  onClose={() => setIsCalendarOpen(false)}
                />
              )}
            </div>

            <button
              type="button"
              onClick={onNextDay}
              className="ds-icon-btn h-8 w-8"
              title="Next Day"
              aria-label="Next day"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>

          {!isToday && (
            <button
              type="button"
              onClick={onSelectToday}
              className="ds-btn ds-btn-secondary h-9 px-3 text-xs"
            >
              Today
            </button>
          )}

          {onManageOverrides && (
            <button
              type="button"
              onClick={onManageOverrides}
              className="ds-btn ds-btn-secondary h-9 px-3 text-xs"
            >
              <CalendarClock className="w-3.5 h-3.5 text-neutral-500" />
              <span>Schedule changes</span>
            </button>
          )}

        </div>
      </div>

      {!isToday && rolloverCount > 0 && (
        <div className="flex flex-col justify-between gap-3 rounded-2xl border border-purple-200 bg-purple-50 p-3.5 text-xs sm:flex-row sm:items-center">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-8 h-8 rounded-xl bg-purple-600 text-white flex items-center justify-center shadow-xs shrink-0">
              <CalendarClock className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-semibold text-neutral-950 text-xs">
                  Rollover &amp; Follow-up Queue
                </span>
                <span className="font-mono text-[11px] font-semibold px-2 py-0.5 rounded-full bg-purple-100 text-purple-800 border border-purple-200">
                  {rolloverCount} {rolloverCount === 1 ? 'Patient' : 'Patients'}
                </span>
              </div>
              <p className="text-[11px] text-neutral-500 mt-0.5 truncate">
                Postponed report reviews and carryover visits scheduled with priority token prefix (R).
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 self-start sm:self-center shrink-0">
            <span className="text-[11px] font-semibold uppercase tracking-wider px-2.5 py-1 rounded-lg bg-white border border-purple-200 text-purple-900 shadow-2xs">
              Priority Review
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
