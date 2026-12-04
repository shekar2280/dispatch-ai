'use client';

import React, { useState } from 'react';
import {
  Users,
  CalendarCheck,
  UserX,
  Clock,
  BarChart3,
  PieChart,
  Loader2,
  PhoneCall,
  UserPlus,
  Banknote,
  RefreshCw,
} from 'lucide-react';
import { useClinicStore } from '../store';
import { useClinicAnalyticsQuery } from '../_hooks/useClinicQueries';
import { useMoneyFormatter } from '../_hooks/useMoneyFormatter';
import { AnalyticsPageSkeleton } from '../_components/ClinicSkeletons';

export default function ClinicAnalyticsPage() {
  const orgId = useClinicStore((s) => s.orgId);
  const [selectedPeriod, setSelectedPeriod] = useState<'week' | 'month' | 'year'>('month');

  const {
    data: clinicAnalytics,
    isLoading: isAnalyticsLoading,
    isRefetching,
    refetch,
  } = useClinicAnalyticsQuery(orgId, selectedPeriod);
  const money = useMoneyFormatter();

  const trends = clinicAnalytics?.daily_trends || [];
  const maxTotal = Math.max(...trends.map((t) => t.total), 1);
  const totalBookings = clinicAnalytics?.total_appointments ?? clinicAnalytics?.total_appointments_30d ?? 0;
  const completedCount = clinicAnalytics?.completed_count ?? clinicAnalytics?.completed_count_30d ?? 0;
  const completionRate = clinicAnalytics?.completion_rate_pct ?? (totalBookings > 0 ? Math.round((completedCount / totalBookings) * 100) : 0);
  const noShowRate = clinicAnalytics?.no_show_rate_pct ?? 0;
  const utilization = clinicAnalytics?.slot_utilization_pct ?? 0;
  const totalRevenue = clinicAnalytics?.total_revenue ?? 0;
  const upiRevenue = clinicAnalytics?.upi_revenue ?? 0;
  const cashRevenue = clinicAnalytics?.cash_revenue ?? 0;
  const sources = clinicAnalytics?.source_breakdown || { ai_voice: 0, walk_in: 0, manual: 0 };
  const totalSourceVisits = (sources.ai_voice + sources.walk_in + sources.manual) || 1;

  const periodLabel =
    selectedPeriod === 'week'
      ? 'Past 7 Days'
      : selectedPeriod === 'month'
      ? 'Past 30 Days'
      : 'Past 12 Months';

  return (
    <div className="min-h-full flex flex-col gap-5 font-sans text-neutral-900 pb-24 lg:pb-16">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="ds-page-title">
            Practice Growth &amp; Clinical Analytics
          </h1>
          <p className="ds-page-sub">
            Practice activity, completion metrics, slot utilization, and revenue performance.
          </p>
        </div>

        <div className="flex items-center gap-2 self-start sm:self-center">
          <div className="flex items-center gap-0.5 rounded-xl bg-neutral-200/70 p-1">
            {(['week', 'month', 'year'] as const).map((period) => (
              <button
                key={period}
                type="button"
                onClick={() => setSelectedPeriod(period)}
                className={`px-3 h-7 rounded-lg text-xs font-semibold capitalize transition-all whitespace-nowrap cursor-pointer ${
                  selectedPeriod === period
                    ? 'bg-white text-ink shadow-xs'
                    : 'text-neutral-600 hover:text-neutral-900'
                }`}
              >
                {period === 'week' ? 'Week' : period === 'month' ? 'Month' : 'Year'}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => refetch()}
            disabled={isRefetching}
            className="ds-icon-btn border border-line bg-white shadow-xs cursor-pointer"
            title="Refresh"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isRefetching ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {isAnalyticsLoading && !clinicAnalytics ? (
        <AnalyticsPageSkeleton />
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
            <div className="ds-card p-4 flex flex-col justify-between">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-neutral-500">
                  Bookings ({selectedPeriod})
                </span>
                <CalendarCheck className="w-4 h-4 text-neutral-400" />
              </div>
              <p className="ds-metric mt-3">{totalBookings}</p>
              <p className="text-[11px] text-neutral-500 mt-1">
                Completed: <strong className="text-neutral-800">{completedCount}</strong> ({completionRate}%)
              </p>
            </div>

            <div className="ds-card p-4 flex flex-col justify-between">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-neutral-500">
                  Revenue ({selectedPeriod})
                </span>
                <Banknote className="w-4 h-4 text-neutral-400" />
              </div>
              <p className="ds-metric mt-3">{money(totalRevenue)}</p>
              <p className="text-[11px] text-neutral-500 mt-1">
                UPI: <strong className="text-neutral-800">{money(upiRevenue)}</strong> • Cash: <strong className="text-neutral-800">{money(cashRevenue)}</strong>
              </p>
            </div>

            <div className="ds-card p-4 flex flex-col justify-between">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-neutral-500">
                  OPD Slot Utilization
                </span>
                <Clock className="w-4 h-4 text-neutral-400" />
              </div>
              <p className="ds-metric mt-3">{utilization}%</p>
              <p className="text-[11px] text-neutral-500 mt-1">
                Active schedule occupancy
              </p>
            </div>

            <div className="ds-card p-4 flex flex-col justify-between">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-neutral-500">
                  No-Show Rate
                </span>
                <UserX className="w-4 h-4 text-neutral-400" />
              </div>
              <p className="ds-metric mt-3">{noShowRate}%</p>
              <p className="text-[11px] text-neutral-500 mt-1">
                Expired or unattended slots
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 flex-1 min-h-0">
            <div className="lg:col-span-8 rounded-2xl border border-line bg-white p-5 shadow-card flex flex-col justify-between">
              <div className="flex items-center justify-between pb-3 border-b border-neutral-100">
                <div>
                  <h3 className="ds-section-title">
                    {periodLabel} Appointments &amp; Attendance Trend
                  </h3>
                  <p className="text-[11px] text-neutral-500">Appointment distribution across {selectedPeriod}</p>
                </div>
                <BarChart3 className="w-4 h-4 text-neutral-400" />
              </div>

              <div className="relative flex-1 min-h-[220px] flex flex-col justify-end pt-6 select-none">
                <div className="absolute inset-0 flex flex-col justify-between pointer-events-none pb-7">
                  <div className="border-b border-dashed border-neutral-100 w-full flex items-center justify-between text-[11px] text-neutral-400 font-mono">
                    <span>{maxTotal}</span>
                  </div>
                  <div className="border-b border-dashed border-neutral-100 w-full flex items-center justify-between text-[11px] text-neutral-400 font-mono">
                    <span>{Math.round(maxTotal / 2)}</span>
                  </div>
                  <div className="border-b border-neutral-200 w-full" />
                </div>

                <div className="relative z-10 flex items-end justify-between gap-1 sm:gap-1.5 h-44 pb-1">
                  {trends.map((item, idx) => {
                    const percentage = Math.round((item.total / maxTotal) * 100);
                    const shouldShowLabel =
                      selectedPeriod === 'week'
                        ? true
                        : selectedPeriod === 'year'
                        ? true
                        : idx === 0 ||
                          idx === Math.floor(trends.length / 4) ||
                          idx === Math.floor(trends.length / 2) ||
                          idx === Math.floor((trends.length * 3) / 4) ||
                          idx === trends.length - 1;

                    return (
                      <div
                        key={item.date || idx}
                        title={`${item.day_label || item.date}: ${item.total} total`}
                        className="flex-1 flex flex-col items-center h-full justify-end group relative min-w-0"
                      >
                        <div className="absolute -top-7 hidden group-hover:flex items-center px-2 py-0.5 rounded-md bg-neutral-900 text-white text-[11px] font-mono whitespace-nowrap z-30 shadow-card">
                          <span>{item.day_label || item.date}: {item.total} total</span>
                        </div>

                        <div className="w-full flex justify-center items-end h-full">
                          <div
                            style={{ height: item.total > 0 ? `${percentage}%` : '2px' }}
                            className={`w-full max-w-[12px] sm:max-w-[16px] transition-all duration-150 ${
                              item.total > 0
                                ? 'bg-brand-500 group-hover:bg-brand-700 rounded-t-[4px]'
                                : 'bg-neutral-200'
                            }`}
                          />
                        </div>

                        <div className="h-5 flex items-center justify-center mt-1">
                          {shouldShowLabel ? (
                            <span className="text-[11px] font-medium text-neutral-500 whitespace-nowrap">
                              {item.day_label}
                            </span>
                          ) : (
                            <span className="w-1 h-1 rounded-full bg-neutral-200" />
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>

            <div className="lg:col-span-4 rounded-2xl border border-line bg-white p-5 shadow-card flex flex-col justify-between">
              <div className="flex items-center justify-between pb-3 border-b border-neutral-100">
                <h3 className="ds-section-title">
                  Booking Sources
                </h3>
                <PieChart className="w-4 h-4 text-neutral-400" />
              </div>

              <div className="flex flex-col gap-4 py-4">
                <div>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="font-semibold text-neutral-800 flex items-center gap-1.5">
                      <PhoneCall className="w-3.5 h-3.5 text-brand-600" />
                      AI Voice Receptionist
                    </span>
                    <span className="font-semibold text-neutral-900">
                      {sources.ai_voice} ({Math.round((sources.ai_voice / totalSourceVisits) * 100)}%)
                    </span>
                  </div>
                  <div className="w-full h-2 rounded-full bg-neutral-100 overflow-hidden">
                    <div
                      style={{ width: `${Math.round((sources.ai_voice / totalSourceVisits) * 100)}%` }}
                      className="h-full bg-brand-600 rounded-full"
                    />
                  </div>
                </div>

                <div>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="font-semibold text-neutral-800 flex items-center gap-1.5">
                      <Users className="w-3.5 h-3.5 text-cyan-600" />
                      Walk-In Patients
                    </span>
                    <span className="font-semibold text-neutral-900">
                      {sources.walk_in} ({Math.round((sources.walk_in / totalSourceVisits) * 100)}%)
                    </span>
                  </div>
                  <div className="w-full h-2 rounded-full bg-neutral-100 overflow-hidden">
                    <div
                      style={{ width: `${Math.round((sources.walk_in / totalSourceVisits) * 100)}%` }}
                      className="h-full bg-cyan-500 rounded-full"
                    />
                  </div>
                </div>

                <div>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="font-semibold text-neutral-800 flex items-center gap-1.5">
                      <UserPlus className="w-3.5 h-3.5 text-neutral-600" />
                      Staff Manual Booking
                    </span>
                    <span className="font-semibold text-neutral-900">
                      {sources.manual} ({Math.round((sources.manual / totalSourceVisits) * 100)}%)
                    </span>
                  </div>
                  <div className="w-full h-2 rounded-full bg-neutral-100 overflow-hidden">
                    <div
                      style={{ width: `${Math.round((sources.manual / totalSourceVisits) * 100)}%` }}
                      className="h-full bg-neutral-400 rounded-full"
                    />
                  </div>
                </div>
              </div>

              <p className="text-[11px] text-neutral-400 border-t border-neutral-100 pt-3">
                Live reports synced with your clinic appointment records.
              </p>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
