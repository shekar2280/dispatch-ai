'use client';

import React from 'react';

export function DashboardSkeleton({ variant = 'neutral' }: { variant?: 'neutral' | 'active' }) {
  return (
    <div className="min-h-full flex flex-col gap-4 font-sans text-ink pb-10 select-none" aria-busy="true">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
        <div>
          <h1 className="ds-page-title">
            Consultation Desk
          </h1>
          <p className="ds-page-sub">
            Active patient chamber, clinical notes, vitals, and next-in-line handoff
          </p>
        </div>
        <div className="h-9 w-44 rounded-xl ds-skeleton self-start sm:self-center" aria-hidden="true" />
      </div>

      <div
        aria-hidden="true"
        className="flex flex-col gap-2 border-b border-line pb-3.5 sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="flex items-center gap-5">
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-ink/15" />
            <div className="ds-skeleton h-3.5 w-16 rounded-md" />
          </div>
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-ink/15" />
            <div className="ds-skeleton h-3.5 w-16 rounded-md" />
          </div>
        </div>
        <div className="ds-skeleton h-4 w-44 rounded-md" />
      </div>

      {variant === 'active' ? (
        <div className="flex flex-col gap-5 flex-1" aria-hidden="true">
          <div className="ds-card p-4 sm:p-6 flex flex-col gap-5">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b border-ink/[0.08] pb-4">
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <div className="h-6 w-48 ds-skeleton rounded-lg" />
                  <div className="h-5 w-16 ds-skeleton rounded-md" />
                </div>
                <div className="h-3.5 w-72 max-w-full ds-skeleton rounded-md" />
              </div>
              <div className="flex items-center gap-2">
                <div className="h-8 w-32 rounded-lg ds-skeleton" />
                <div className="h-8 w-28 rounded-lg ds-skeleton" />
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
              <div className="lg:col-span-8 flex flex-col gap-4">
                <div className="rounded-xl border border-ink/[0.12] bg-wash/40 p-4 space-y-2">
                  <div className="h-3.5 w-32 ds-skeleton rounded-md" />
                  <div className="h-10 w-full bg-white rounded-lg border border-ink/[0.12]" />
                </div>
                <div className="rounded-xl border border-ink/[0.12] bg-wash/40 p-4 space-y-2">
                  <div className="h-3.5 w-28 ds-skeleton rounded-md" />
                  <div className="h-44 w-full bg-white rounded-lg border border-ink/[0.12]" />
                </div>
                <div className="flex justify-end">
                  <div className="h-8 w-28 rounded-lg ds-skeleton" />
                </div>
              </div>

              <div className="lg:col-span-4 rounded-xl border border-ink/[0.12] bg-wash/30 p-4 space-y-3 h-[380px]">
                <div className="flex items-center justify-between border-b border-ink/[0.08] pb-2.5">
                  <div className="h-4 w-36 ds-skeleton rounded-md" />
                  <div className="h-4 w-16 ds-skeleton rounded-full" />
                </div>
                <div className="space-y-2.5">
                  {[1, 2, 3].map((i) => (
                    <div key={i} className="p-3 rounded-lg bg-white border border-ink/[0.12] space-y-1.5">
                      <div className="h-3.5 w-24 ds-skeleton rounded-md" />
                      <div className="h-3 w-40 ds-skeleton rounded-md" />
                      <div className="h-6 w-full bg-wash/40 rounded" />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="ds-card px-6 py-8" aria-hidden="true">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-start gap-4">
              <div className="h-11 w-11 shrink-0 rounded-xl ds-skeleton" />
              <div className="space-y-2 pt-0.5">
                <div className="h-4 w-52 ds-skeleton rounded-md" />
                <div className="h-3 w-80 max-w-full ds-skeleton rounded-md" />
              </div>
            </div>
            <div className="h-9 w-40 rounded-xl ds-skeleton shrink-0 self-start sm:self-center" />
          </div>
        </div>
      )}
    </div>
  );
}

export function ScheduleTableRowsSkeleton() {
  return (
    <div className="divide-y divide-ink/[0.08] select-none">
      {[1, 2, 3].map((i) => (
        <div key={i} className="px-4 py-3 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex items-center gap-3 flex-1 min-w-0">
            <div className="w-14 h-7 ds-skeleton rounded-lg shrink-0" />
            <div className="space-y-1.5 flex-1 min-w-0">
              <div className="h-3.5 ds-skeleton rounded-md w-36" />
              <div className="h-2.5 ds-skeleton rounded-md w-48" />
            </div>
          </div>
          <div className="flex items-center gap-2.5 shrink-0">
            <div className="w-20 h-6 ds-skeleton rounded-full" />
            <div className="w-20 h-6 ds-skeleton rounded-xl" />
            <div className="w-24 h-8 ds-skeleton rounded-xl" />
            <div className="w-8 h-8 ds-skeleton rounded-lg" />
          </div>
        </div>
      ))}
    </div>
  );
}

function ScheduleTableSkeleton() {
  return (
    <div className="bg-white rounded-2xl border border-ink/[0.12] shadow-xs w-full relative overflow-hidden select-none">
      <div className="p-3 sm:px-4 sm:py-3 border-b border-ink/[0.1] flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-wash/50 rounded-t-2xl">
        <div className="flex items-center p-0.5 rounded-xl bg-ink/[0.08]">
          <span className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-white text-ink shadow-xs">
            Waiting Room
          </span>
          <span className="px-3.5 py-1.5 rounded-lg text-xs font-semibold text-neutral-600">
            Upcoming
          </span>
          <span className="px-3.5 py-1.5 rounded-lg text-xs font-semibold text-neutral-600">
            Completed
          </span>
          <span className="px-3.5 py-1.5 rounded-lg text-xs font-semibold text-neutral-600">
            All Patients
          </span>
        </div>
        <div className="relative w-full sm:w-64">
          <div className="h-9 pl-9 pr-4 text-xs bg-white border border-ink/[0.12] rounded-xl flex items-center text-neutral-500">
            Search patient, phone, token...
          </div>
        </div>
      </div>

      <div className="px-4 py-2.5 bg-wash/30 border-b border-ink/[0.08] flex items-center justify-between">
        <span className="text-xs font-semibold text-ink tracking-tight">Checked-in Patients</span>
        <span className="text-[11px] font-medium text-neutral-600">Ready for consultation</span>
      </div>

      <ScheduleTableRowsSkeleton />
    </div>
  );
}

export function SchedulePageSkeleton() {
  return (
    <div className="w-full space-y-4 pb-12 font-sans text-ink select-none">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
        <div>
          <h1 className="ds-page-title">Clinic Schedule</h1>
          <p className="ds-page-sub">Appointments, check-ins, and consultation queue</p>
        </div>
        <div className="flex items-center gap-2 self-start sm:self-center" aria-hidden="true">
          <div className="h-9 w-40 rounded-xl ds-skeleton" />
          <div className="h-9 w-16 rounded-xl ds-skeleton" />
          <div className="h-9 w-36 rounded-xl ds-skeleton" />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-8 space-y-4 w-full min-w-0">
          <ScheduleTableSkeleton />
        </div>

        <div className="lg:col-span-4 space-y-3 w-full min-w-0">
          <div className="rounded-2xl border border-ink/[0.12] bg-white p-4 shadow-xs space-y-3">
            <div className="flex items-center justify-between border-b border-ink/[0.08] pb-3">
              <span className="text-xs font-semibold text-ink">OPD Slot Matrix</span>
            </div>
            <div className="grid grid-cols-2 gap-2">
              {[1, 2, 3, 4, 5, 6].map((i) => (
                <div key={i} className="h-14 rounded-xl bg-wash/30 border border-ink/[0.08] p-2.5 space-y-1.5">
                  <div className="h-3 w-16 ds-skeleton rounded-md" />
                  <div className="h-2.5 w-12 ds-skeleton rounded-md" />
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export function CallsPageSkeleton() {
  return (
    <div className="space-y-5 select-none">
      <div className="space-y-2.5">
        <div className="flex items-center gap-2.5 px-1 pt-1">
          <div className="h-3.5 w-20 ds-skeleton rounded-md" />
          <div className="h-3.5 w-14 ds-skeleton rounded-full" />
          <div className="h-px bg-ink/[0.1] flex-1" />
        </div>

        <div className="space-y-2">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="rounded-2xl border border-ink/[0.12] p-3.5 sm:p-4 bg-white shadow-xs flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
            >
              <div className="flex items-center gap-3 min-w-0">
                <div className="w-9 h-9 rounded-xl bg-wash/50 border border-ink/[0.12] shrink-0" />
                <div className="space-y-1.5 flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <div className="h-4 w-32 ds-skeleton rounded-md font-mono" />
                    <div className="h-3.5 w-28 ds-skeleton rounded-md" />
                  </div>
                  <div className="h-3 w-48 ds-skeleton rounded-md" />
                </div>
              </div>
              <div className="flex items-center gap-2.5 shrink-0 self-end sm:self-center">
                <div className="w-20 h-6 ds-skeleton rounded-full" />
                <div className="w-20 h-6 ds-skeleton rounded-full" />
                <div className="w-20 h-8 ds-skeleton rounded-xl" />
                <div className="w-24 h-8 ds-skeleton rounded-xl" />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function PatientsDirectorySkeleton() {
  return (
    <div className="flex-1 grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(420px,1.1fr)] min-h-0 select-none">
      <section className="flex flex-col overflow-hidden rounded-xl border border-ink/[0.12] bg-white shadow-xs h-full">
        <div className="border-b border-ink/[0.1] p-4 shrink-0 bg-white space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink">Directory</h2>
            <div className="h-4 w-16 ds-skeleton rounded-lg" />
          </div>
          <div className="h-9 w-full bg-wash/40 border border-ink/[0.12] rounded-lg" />
        </div>
        <div className="divide-y divide-ink/[0.08] flex-1 overflow-hidden">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="p-3.5 flex items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-full bg-wash/50 border border-ink/[0.12]" />
                <div className="space-y-1.5">
                  <div className="h-3.5 w-32 ds-skeleton rounded-md" />
                  <div className="h-2.5 w-24 ds-skeleton rounded-md" />
                </div>
              </div>
              <div className="flex items-center gap-2">
                <div className="h-5 w-12 ds-skeleton rounded-md" />
                <div className="w-4 h-4 ds-skeleton rounded-md" />
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="hidden xl:flex flex-col rounded-xl border border-ink/[0.12] bg-white shadow-xs p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-ink/[0.08] pb-4">
          <div className="space-y-2">
            <div className="h-6 w-44 ds-skeleton rounded-lg" />
            <div className="h-3 w-56 ds-skeleton rounded-md" />
          </div>
          <div className="h-6 w-20 ds-skeleton rounded-full" />
        </div>
        <div className="grid grid-cols-4 gap-2">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-16 bg-wash/30 rounded-xl border border-ink/[0.08] p-2.5 space-y-1">
              <div className="h-2.5 w-12 ds-skeleton rounded-md" />
              <div className="h-4 w-14 ds-skeleton rounded-md" />
            </div>
          ))}
        </div>
        <div className="h-28 bg-wash/30 rounded-xl border border-ink/[0.08] p-3 space-y-2">
          <div className="h-3 w-28 ds-skeleton rounded-md" />
          <div className="h-14 w-full bg-white rounded border border-ink/[0.12]" />
        </div>
        <div className="h-36 bg-wash/30 rounded-xl border border-ink/[0.08]" />
      </section>
    </div>
  );
}

export function PatientsPageSkeleton() {
  return (
    <div className="min-h-full lg:h-[calc(100vh-80px)] flex flex-col font-sans text-ink pb-24 lg:pb-4 select-none">
      <div className="mb-4 flex flex-col justify-between gap-4 sm:flex-row sm:items-end shrink-0">
        <div>
          <h1 className="ds-page-title">Patients</h1>
          <p className="ds-page-sub">
            Manage clinical records, consultation history, and patient notes.
          </p>
        </div>
      </div>
      <PatientsDirectorySkeleton />
    </div>
  );
}

export function RevenuePageSkeleton() {
  return (
    <div className="w-full space-y-4 pb-24 lg:pb-12 text-ink select-none">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="p-3.5 rounded-xl bg-white border border-ink/[0.12] shadow-xs space-y-2">
            <div className="flex items-center justify-between">
              <div className="h-3 ds-skeleton rounded-md w-20" />
              <div className="w-3.5 h-3.5 ds-skeleton rounded-md" />
            </div>
            <div className="h-7 ds-skeleton rounded-md w-24" />
            <div className="mt-2 pt-2 border-t border-ink/[0.08]">
              <div className="h-2.5 ds-skeleton rounded-md w-28" />
            </div>
          </div>
        ))}
      </div>

      <div className="bg-white rounded-xl border border-ink/[0.12] shadow-xs overflow-hidden w-full">
        <div className="hidden md:grid md:grid-cols-12 px-4 py-2 bg-wash/40 border-b border-ink/[0.08] text-[11px] font-semibold text-neutral-600 uppercase tracking-wider">
          <div className="col-span-2">Time &amp; Date</div>
          <div className="col-span-3">Patient</div>
          <div className="col-span-2">Booking Type</div>
          <div className="col-span-2">Status</div>
          <div className="col-span-1">Amount</div>
          <div className="col-span-2 text-right">Settlement Action</div>
        </div>

        <div className="divide-y divide-ink/[0.08]">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="px-4 py-2.5 flex flex-col md:grid md:grid-cols-12 md:items-center gap-2 md:gap-0">
              <div className="col-span-2 flex items-center gap-2">
                <div className="h-5 w-14 ds-skeleton rounded-md" />
                <div className="h-3 w-16 ds-skeleton rounded-md" />
              </div>
              <div className="col-span-3 space-y-1">
                <div className="h-3.5 w-32 ds-skeleton rounded-md" />
                <div className="h-2.5 w-24 ds-skeleton rounded-md" />
              </div>
              <div className="col-span-2">
                <div className="h-5 w-24 ds-skeleton rounded-md" />
              </div>
              <div className="col-span-2">
                <div className="h-5 w-24 ds-skeleton rounded-full" />
              </div>
              <div className="col-span-1">
                <div className="h-4 w-12 ds-skeleton rounded-md" />
              </div>
              <div className="col-span-2 flex justify-end gap-1.5">
                <div className="h-7 w-14 ds-skeleton rounded-lg" />
                <div className="h-7 w-16 ds-skeleton rounded-lg" />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function AnalyticsPageSkeleton() {
  return (
    <div className="min-h-full flex flex-col gap-5 font-sans text-ink pb-24 lg:pb-16 select-none">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="p-4 rounded-xl bg-white border border-ink/[0.12] shadow-xs flex flex-col justify-between space-y-3">
            <div className="flex items-center justify-between">
              <div className="h-3 ds-skeleton rounded-md w-24" />
              <div className="w-4 h-4 ds-skeleton rounded-md" />
            </div>
            <div className="h-8 ds-skeleton rounded-md w-20" />
            <div className="h-3 ds-skeleton rounded-md w-32" />
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 flex-1 min-h-0">
        <div className="lg:col-span-8 rounded-2xl border border-ink/[0.12] bg-white p-5 shadow-xs flex flex-col justify-between space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-ink/[0.08]">
            <div className="space-y-1">
              <div className="h-4 ds-skeleton rounded-md w-56" />
              <div className="h-3 ds-skeleton rounded-md w-44" />
            </div>
            <div className="w-4 h-4 ds-skeleton rounded-md" />
          </div>

          <div className="relative flex-1 min-h-[220px] flex flex-col justify-end pt-6 select-none">
            <div className="absolute inset-0 flex flex-col justify-between pointer-events-none pb-7">
              <div className="border-b border-dashed border-ink/[0.08] w-full h-1" />
              <div className="border-b border-dashed border-ink/[0.08] w-full h-1" />
              <div className="border-b border-ink/[0.12] w-full" />
            </div>

            <div className="relative z-10 flex items-end justify-between gap-1.5 h-44 pb-1">
              {[35, 60, 20, 85, 50, 100, 40, 75, 30, 90, 65, 45, 80, 55].map((h, i) => (
                <div key={i} className="flex-1 flex flex-col items-center h-full justify-end">
                  <div style={{ height: `${h}%` }} className="w-full max-w-[12px] bg-ink/[0.12] rounded-t-[2px]" />
                </div>
              ))}
            </div>

            <div className="h-5 flex items-center justify-between mt-1 px-1">
              <div className="h-2.5 w-8 ds-skeleton rounded-md" />
              <div className="h-2.5 w-8 ds-skeleton rounded-md" />
              <div className="h-2.5 w-8 ds-skeleton rounded-md" />
              <div className="h-2.5 w-8 ds-skeleton rounded-md" />
            </div>
          </div>
        </div>

        <div className="lg:col-span-4 rounded-2xl border border-ink/[0.12] bg-white p-5 shadow-xs flex flex-col justify-between space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-ink/[0.08]">
            <div className="h-4 ds-skeleton rounded-md w-32" />
            <div className="w-4 h-4 ds-skeleton rounded-md" />
          </div>

          <div className="flex flex-col gap-5 py-4">
            {[1, 2, 3].map((i) => (
              <div key={i} className="space-y-2">
                <div className="flex items-center justify-between">
                  <div className="h-3.5 ds-skeleton rounded-md w-32" />
                  <div className="h-3.5 ds-skeleton rounded-md w-16" />
                </div>
                <div className="w-full h-2 rounded-full bg-ink/[0.06] overflow-hidden">
                  <div className="h-full bg-ink/[0.18] rounded-full w-2/3" />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function SettingsPageSkeleton() {
  return (
    <div className="h-full flex flex-col md:flex-row font-sans text-ink min-h-0 bg-canvas select-none">
      <aside className="w-full md:w-[220px] md:shrink-0 border-b md:border-b-0 md:border-r border-ink/[0.12] bg-white/70 p-2.5 md:p-3.5 space-y-4">
        <div>
          <h2 className="hidden md:block text-[11px] font-semibold uppercase tracking-wider text-neutral-500 px-2.5 pt-1">
            Clinic settings
          </h2>
        </div>
        <div className="space-y-1">
          <div className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-ink text-canvas">
            Profile
          </div>
          <div className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-neutral-600">
            Appointments &amp; hours
          </div>
          <div className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-neutral-600">
            Staff access
          </div>
          <div className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-neutral-600">
            Voice &amp; greeting
          </div>
          <div className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-neutral-600">
            Plan &amp; usage
          </div>
        </div>
      </aside>

      <main className="flex-1 p-4 md:p-6 space-y-5">
        <div className="rounded-2xl border border-line bg-white p-6 shadow-card space-y-4">
          <div className="border-b border-ink/[0.08] pb-4 space-y-2">
            <div className="h-5 w-44 ds-skeleton rounded-lg" />
            <div className="h-3.5 w-72 ds-skeleton rounded-md" />
          </div>
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="space-y-1.5">
                <div className="h-3 w-28 ds-skeleton rounded-md" />
                <div className="h-10 w-full bg-wash/30 border border-ink/[0.1] rounded-xl" />
              </div>
            ))}
          </div>
        </div>
      </main>
    </div>
  );
}

export function ArrivalWindowsSkeleton() {
  return (
    <div className="bg-white rounded-2xl border border-ink/[0.12] shadow-xs p-4 space-y-3.5 select-none">
      <div className="flex items-center justify-between gap-2 border-b border-ink/[0.08] pb-3">
        <div className="space-y-1.5">
          <div className="h-3.5 w-32 ds-skeleton rounded-md" />
          <div className="h-2.5 w-24 ds-skeleton rounded-md" />
        </div>
        <div className="h-5 w-20 ds-skeleton rounded-full" />
      </div>

      <div className="p-1 bg-ink/[0.06] rounded-xl flex items-center gap-1 border border-ink/[0.12]">
        <div className="flex-1 h-7 bg-white rounded-lg shadow-xs" />
        <div className="flex-1 h-7 bg-transparent rounded-lg" />
      </div>

      <div className="space-y-2.5 pt-0.5">
        <div className="flex items-center justify-between px-0.5">
          <div className="h-3 w-36 ds-skeleton rounded-md" />
          <div className="h-4 w-14 ds-skeleton rounded-md" />
        </div>

        <div className="grid grid-cols-2 gap-2">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div
              key={i}
              className="p-2.5 rounded-xl border border-ink/[0.12] bg-wash/30 flex flex-col justify-between gap-3 h-[76px]"
            >
              <div className="flex items-center justify-between gap-1">
                <div className="h-3.5 w-14 ds-skeleton rounded-md" />
                <div className="h-3.5 w-12 ds-skeleton rounded-md" />
              </div>
              <div className="flex items-center justify-between gap-1 pt-1 border-t border-ink/[0.08]">
                <div className="flex items-center gap-1">
                  <div className="w-1.5 h-1.5 rounded-full ds-skeleton" />
                  <div className="w-1.5 h-1.5 rounded-full ds-skeleton" />
                  <div className="h-2.5 w-4 ds-skeleton rounded-md ml-1" />
                </div>
                <div className="h-3 w-10 ds-skeleton rounded-md" />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function AppShellSkeleton() {
  return (
    <div className="flex h-dvh w-full overflow-hidden bg-canvas select-none" aria-busy="true" aria-label="Loading workspace">
      <aside className="hidden lg:flex h-dvh w-16 shrink-0 flex-col items-center gap-3 border-r border-ink/[0.08] bg-white py-4">
        <div className="ds-skeleton h-9 w-9 rounded-xl" />
        <div className="mt-2 flex w-full flex-col items-center gap-2 px-3">
          {Array.from({ length: 7 }).map((_, i) => (
            <div key={i} className="ds-skeleton h-9 w-9 rounded-lg" />
          ))}
        </div>
        <div className="mt-auto w-full px-3">
          <div className="ds-skeleton h-11 w-full rounded-xl" />
        </div>
      </aside>

      <div className="flex h-dvh min-w-0 flex-1 flex-col overflow-hidden">
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-ink/[0.08] bg-white px-4 sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <div className="ds-skeleton h-5 w-28 rounded-md" />
            <div className="ds-skeleton h-6 w-24 rounded-full" />
          </div>
          <div className="flex items-center gap-2">
            <div className="ds-skeleton h-7 w-24 rounded-full" />
            <div className="ds-skeleton h-8 w-36 rounded-xl" />
            <div className="ds-skeleton h-9 w-36 rounded-xl" />
            <div className="ds-skeleton h-9 w-9 rounded-full" />
          </div>
        </header>

        <main className="flex-1 overflow-auto p-4 sm:p-6">
          <div className="flex flex-col gap-4">
            <div className="flex items-center justify-between">
              <div className="space-y-2">
                <div className="ds-skeleton h-6 w-56 rounded-md" />
                <div className="ds-skeleton h-3 w-80 max-w-full rounded-md" />
              </div>
              <div className="ds-skeleton h-8 w-40 rounded-lg" />
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {Array.from({ length: 4 }).map((_, i) => (
                <div key={i} className="ds-card px-4 py-3.5 space-y-3">
                  <div className="ds-skeleton h-3 w-14 rounded-md" />
                  <div className="ds-skeleton h-7 w-10 rounded-md" />
                </div>
              ))}
            </div>
            <div className="ds-card p-6 min-h-[360px]">
              <div className="space-y-3">
                <div className="ds-skeleton h-4 w-40 rounded-md" />
                <div className="ds-skeleton h-3 w-72 max-w-full rounded-md" />
              </div>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
