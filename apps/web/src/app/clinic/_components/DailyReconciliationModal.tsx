'use client';

import React, { useState } from 'react';
import {
  X,
  Printer,
  Calendar,
  Banknote,
  QrCode,
  DollarSign,
  AlertCircle,
  Users,
  CheckCircle2,
  Clock,
} from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { httpClient } from '@/lib/api/httpClient';
import { DailyCashReconciliation } from '../types';
import { useMoneyFormatter } from '../_hooks/useMoneyFormatter';
import { formatTime12h } from '../schedule/_utils/timeUtils';

interface DailyReconciliationModalProps {
  isOpen: boolean;
  onClose: () => void;
  orgId: string | null;
}

export default function DailyReconciliationModal({
  isOpen,
  onClose,
  orgId,
}: DailyReconciliationModalProps) {
  const money = useMoneyFormatter();
  const [selectedDate, setSelectedDate] = useState(() => new Date().toISOString().split('T')[0]);

  const { data, isLoading, refetch } = useQuery({
    queryKey: ['daily-reconciliation', orgId, selectedDate],
    queryFn: () =>
      httpClient.get<DailyCashReconciliation>(
        `/api/v1/appointments/billing/daily-reconciliation?target_date=${selectedDate}`,
        { orgId }
      ),
    enabled: isOpen && Boolean(orgId),
  });

  if (!isOpen) return null;

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-neutral-200 bg-white shadow-2xl">
        <header className="flex items-center justify-between border-b border-neutral-200 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-blue-600 ring-1 ring-blue-100">
              <Banknote className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-neutral-900">End-of-Day Summary</h2>
              <p className="text-xs text-neutral-400">Daily cash, UPI, and doctor billing summary</p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-neutral-50 px-2.5 py-1 text-xs">
              <Calendar className="h-3.5 w-3.5 text-neutral-500" />
              <input
                type="date"
                value={selectedDate}
                onChange={(e) => setSelectedDate(e.target.value)}
                className="bg-transparent font-medium text-neutral-800 outline-none"
              />
            </div>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-neutral-400 hover:bg-neutral-100 hover:text-neutral-700"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </header>

        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {isLoading ? (
            <div className="flex min-h-[250px] items-center justify-center">
              <div className="h-5 w-5 animate-spin rounded-full border-2 border-emerald-500 border-t-transparent" />
            </div>
          ) : !data ? (
            <p className="text-xs text-neutral-500 text-center py-12">No collection data found for this date.</p>
          ) : (
            <>
              <div className="grid grid-cols-3 gap-3">
                <div className="rounded-xl border border-neutral-200 bg-neutral-50/70 p-4">
                  <div className="flex items-center justify-between text-neutral-500">
                    <span className="text-xs font-semibold">Cash in Drawer</span>
                    <Banknote className="h-4 w-4 text-emerald-600" />
                  </div>
                  <p className="mt-2 font-mono text-xl font-bold text-neutral-900">
                    {money(data.cash_total)}
                  </p>
                  <span className="mt-1 block text-[11px] text-neutral-500">{data.cash_count} payments</span>
                </div>

                <div className="rounded-xl border border-neutral-200 bg-neutral-50/70 p-4">
                  <div className="flex items-center justify-between text-neutral-500">
                    <span className="text-xs font-semibold">UPI Collections</span>
                    <QrCode className="h-4 w-4 text-blue-600" />
                  </div>
                  <p className="mt-2 font-mono text-xl font-bold text-neutral-900">
                    {money(data.upi_total)}
                  </p>
                  <span className="mt-1 block text-[11px] text-neutral-500">{data.upi_count} payments</span>
                </div>

                <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4">
                  <div className="flex items-center justify-between text-emerald-800">
                    <span className="text-xs font-semibold">Total Revenue</span>
                    <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  </div>
                  <p className="mt-2 font-mono text-xl font-bold text-emerald-800">
                    {money(data.total_collected)}
                  </p>
                  <span className="mt-1 block text-[11px] text-emerald-700">{data.total_transactions} transactions</span>
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 bg-white p-4">
                <h3 className="text-xs font-bold text-neutral-800 uppercase tracking-wider">
                  Doctor Billing Breakdown
                </h3>
                <div className="mt-3 divide-y divide-neutral-100">
                  {data.doctor_breakdown.length === 0 ? (
                    <p className="py-4 text-xs text-neutral-400">No consultations logged for this date.</p>
                  ) : (
                    data.doctor_breakdown.map((doc) => (
                      <div key={doc.doctor_id} className="flex items-center justify-between py-2.5 text-xs">
                        <div>
                          <span className="font-semibold text-neutral-900">{doc.doctor_name}</span>
                          <span className="ml-2 text-neutral-400">{doc.specialization}</span>
                        </div>
                        <div className="flex items-center gap-4">
                          <span className="text-neutral-500">{doc.patient_count} consultations</span>
                          <span className="font-mono font-bold text-neutral-900">
                            {money(doc.billed_revenue)}
                          </span>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {data.pending_bills.length > 0 && (
                <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-4">
                  <div className="flex items-center gap-2 text-amber-800">
                    <AlertCircle className="h-4 w-4 text-amber-600" />
                    <h3 className="text-xs font-bold uppercase tracking-wider">
                      Pending Uncollected Bills ({data.pending_bills.length})
                    </h3>
                  </div>
                  <div className="mt-3 divide-y divide-amber-200/60">
                    {data.pending_bills.map((b) => (
                      <div key={b.appointment_id} className="flex items-center justify-between py-2 text-xs">
                        <div>
                          <span className="font-semibold text-neutral-900">{b.patient_name}</span>
                          {b.patient_phone && <span className="ml-2 font-mono text-neutral-500">{b.patient_phone}</span>}
                        </div>
                        <div className="flex items-center gap-3">
                          {b.appointment_time && <span className="text-neutral-400">{formatTime12h(b.appointment_time)}</span>}
                          <span className="font-mono font-bold text-rose-600">
                            Due: {money(b.fee)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <footer className="flex items-center justify-between border-t border-neutral-200 px-6 py-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-neutral-200 px-4 py-2 text-xs font-semibold text-neutral-600 hover:bg-neutral-100"
          >
            Close
          </button>

          <button
            type="button"
            onClick={handlePrint}
            className="flex items-center gap-1.5 rounded-lg bg-neutral-900 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-neutral-800"
          >
            <Printer className="h-4 w-4" />
            <span>Print Summary</span>
          </button>
        </footer>
      </div>
    </div>
  );
}
