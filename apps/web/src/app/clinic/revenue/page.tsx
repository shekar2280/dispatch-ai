'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  QrCode,
  Banknote,
  Receipt,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
  Printer,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import { useClinicStore } from '../store';
import { useClinicRevenueQuery, useClinicAppointmentsQuery } from '../_hooks/useClinicQueries';
import { useCollectClinicFeeMutation } from '../_hooks/useClinicMutations';
import { useMoneyFormatter } from '../_hooks/useMoneyFormatter';
import { ActionConfirmModal } from '../_components/ActionConfirmModal';
import { RevenuePageSkeleton } from '../_components/ClinicSkeletons';
import QuickBillModal from '../_components/QuickBillModal';
import PrintableReceiptModal from '../_components/PrintableReceiptModal';
import DailyReconciliationModal from '../_components/DailyReconciliationModal';
import { ClinicRevenueTransactionItem } from '../types';

export default function ClinicRevenuePage() {
  const [selectedPeriod, setSelectedPeriod] = useState<'today' | 'week' | 'month' | 'all'>('today');
  const [collectingKey, setCollectingKey] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'all' | 'pending' | 'settled'>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [methodFilter, setMethodFilter] = useState<'all' | 'UPI' | 'Cash'>('all');
  const [filterOpen, setFilterOpen] = useState(false);
  const filterRef = useRef<HTMLDivElement>(null);
  const [billModalTx, setBillModalTx] = useState<ClinicRevenueTransactionItem | null>(null);
  const [receiptModalTx, setReceiptModalTx] = useState<ClinicRevenueTransactionItem | null>(null);
  const [isReconOpen, setIsReconOpen] = useState(false);
  const [pendingCollection, setPendingCollection] = useState<{
    appointmentId: string;
    method: 'UPI' | 'Cash';
    patientName: string;
    amount: number;
  } | null>(null);

  const orgId = useClinicStore((s) => s.orgId);
  const activeRole = useClinicStore((s) => s.activeRole);
  const isReceptionist = activeRole === 'receptionist';
  const {
    data: clinicRevenueData,
    isLoading: isRevenueLoading,
    isRefetching,
    refetch,
  } = useClinicRevenueQuery(orgId, selectedPeriod);
  const collectFeeMutation = useCollectClinicFeeMutation(orgId);
  const { data: visits = [], isLoading: visitsLoading, error: visitsError } = useClinicAppointmentsQuery(orgId);

  const checkedInVisitIds = useMemo(
    () =>
      new Set(
        visits
          .filter((visit) => Boolean(visit.arrived_at) || ['arrived', 'in_progress', 'completed'].includes(visit.status))
          .map((visit) => visit.id),
      ),
    [visits],
  );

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

  const handleCollect = async (appointmentId: string, method: 'UPI' | 'Cash') => {
    setCollectingKey(`${appointmentId}-${method}`);
    try {
      await collectFeeMutation.mutateAsync({ appointmentId, paymentMethod: method });
    } finally {
      setCollectingKey(null);
      setPendingCollection(null);
    }
  };

  const totalSettled = clinicRevenueData?.total_settled || 0;
  const upiTotal = clinicRevenueData?.upi_total || 0;
  const cashTotal = clinicRevenueData?.cash_total || 0;
  const billedToday = clinicRevenueData?.billed_today || 0;
  const transactions = useMemo(() => clinicRevenueData?.transactions ?? [], [clinicRevenueData?.transactions]);
  const money = useMoneyFormatter();
  const totalPending = transactions
    .filter((tx) => tx.status === 'pending' && checkedInVisitIds.has(tx.id))
    .reduce((sum, tx) => sum + Math.max(0, tx.balance_due ?? tx.fee_amount - (tx.amount_paid ?? 0)), 0);

  const settledCount = useMemo(() => transactions.filter((t) => t.status === 'settled').length, [transactions]);
  const pendingCount = useMemo(
    () => transactions.filter((t) => t.status === 'pending' && checkedInVisitIds.has(t.id)).length,
    [transactions, checkedInVisitIds],
  );
  const grossTotal = totalSettled + totalPending;
  const collectionRate = grossTotal > 0 ? Math.round((totalSettled / grossTotal) * 100) : 0;
  const upiShare = grossTotal > 0 ? Math.round((upiTotal / grossTotal) * 100) : 0;
  const cashShare = grossTotal > 0 ? Math.round((cashTotal / grossTotal) * 100) : 0;

  const activeFilterCount = (activeTab !== 'all' ? 1 : 0) + (methodFilter !== 'all' ? 1 : 0);

  const filteredTransactions = useMemo(() => {
    return transactions.filter((tx) => {
      if (activeTab === 'pending' && (tx.status !== 'pending' || !checkedInVisitIds.has(tx.id))) return false;
      if (activeTab === 'settled' && tx.status !== 'settled') return false;
      if (methodFilter !== 'all' && tx.payment_method !== methodFilter && tx.status === 'settled') return false;

      if (!searchQuery.trim()) return true;
      const q = searchQuery.toLowerCase().trim();
      return (
        tx.patient_name.toLowerCase().includes(q) ||
        tx.patient_phone.includes(q) ||
        (tx.appointment_time || '').toLowerCase().includes(q) ||
        (tx.appointment_date || '').toLowerCase().includes(q) ||
        (tx.source || '').toLowerCase().includes(q)
      );
    });
  }, [transactions, activeTab, methodFilter, searchQuery, checkedInVisitIds]);

  const periodLabel =
    selectedPeriod === 'today'
      ? 'Today'
      : selectedPeriod === 'week'
      ? 'This Week'
      : selectedPeriod === 'month'
      ? 'This Month'
      : 'All Time';

  return (
    <div className="w-full space-y-5 pb-24 lg:pb-12 text-neutral-900">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
        <div>
          <h1 className="ds-page-title">
            {isReceptionist ? 'Patient Billing & Fee Collection' : 'Revenue Desk'}
          </h1>
          <p className="ds-page-sub">
            {isReceptionist
              ? 'Collect visit fees, record medicines and procedures, and manage patient receipts'
              : 'Real-time fee collection, payments, and daily cash tracking'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start sm:self-center">
          <div className="flex items-center gap-0.5 rounded-xl bg-neutral-200/70 p-1">
            {(['today', 'week', 'month', 'all'] as const).map((period) => (
              <button
                key={period}
                type="button"
                onClick={() => setSelectedPeriod(period)}
                className={`px-3 h-7 rounded-lg text-xs font-semibold capitalize transition-all whitespace-nowrap ${
                  selectedPeriod === period
                    ? 'bg-white text-ink shadow-xs'
                    : 'text-neutral-600 hover:text-neutral-900'
                }`}
              >
                {period === 'today' ? 'Today' : period === 'week' ? 'Week' : period === 'month' ? 'Month' : 'All'}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setIsReconOpen(true)}
            className="ds-btn ds-btn-sm ds-btn-secondary h-9"
            title="View end-of-day cash and UPI summary"
          >
            <Banknote className="h-4 w-4 text-emerald-600" />
            <span>Day Summary</span>
          </button>

          <button
            type="button"
            onClick={() => refetch()}
            disabled={isRefetching}
            className="ds-icon-btn h-9 w-9 border border-line bg-white shadow-xs"
            title="Refresh"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isRefetching ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {isRevenueLoading && !clinicRevenueData ? (
        <RevenuePageSkeleton />
      ) : (
        <>
          <section className="flex flex-col gap-4 border-b border-line pb-5 lg:flex-row lg:items-end lg:justify-between">
            <div className="space-y-1.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-neutral-400">
                {isReceptionist ? `Front Desk · ${periodLabel}` : `Collected · ${periodLabel}`}
              </p>
              <div className="flex flex-wrap items-baseline gap-3">
                <span className="text-3xl font-bold tracking-tight tabular-nums text-neutral-950">
                  {money(totalSettled)}
                </span>
                <span className="inline-flex items-center rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-800 border border-emerald-200/70">
                  {collectionRate}% collected
                </span>
                {selectedPeriod === 'today' && billedToday > 0 && (
                  <span className="text-xs text-neutral-500 tabular-nums">
                    of {money(billedToday)} billed
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-0.5 text-xs text-neutral-600">
                <span className="inline-flex items-center gap-1.5 tabular-nums">
                  <span className="h-2 w-2 rounded-full bg-emerald-600" />
                  UPI <strong className="font-semibold text-neutral-900">{money(upiTotal)}</strong>
                </span>
                <span className="inline-flex items-center gap-1.5 tabular-nums">
                  <span className="h-2 w-2 rounded-full bg-neutral-800" />
                  Cash <strong className="font-semibold text-neutral-900">{money(cashTotal)}</strong>
                </span>
                <span className="inline-flex items-center gap-1.5 tabular-nums">
                  <span className="h-2 w-2 rounded-full bg-amber-500" />
                  Pending{' '}
                  <strong className="font-semibold text-amber-800">
                    {visitsLoading || visitsError
                      ? '—'
                      : money(totalPending)}
                  </strong>
                  <span className="text-neutral-400">({pendingCount} visits)</span>
                </span>
              </div>
            </div>

            <div className="w-full max-w-sm space-y-1.5">
              <div className="flex items-center justify-between text-[11px] text-neutral-500 tabular-nums">
                <span>Collection mix</span>
                <span>{upiShare}% UPI · {cashShare}% Cash</span>
              </div>
              <div className="flex h-2 w-full overflow-hidden rounded-full bg-neutral-200/80">
                {upiShare > 0 && (
                  <div className="bg-emerald-600 transition-all" style={{ width: `${upiShare}%` }} />
                )}
                {cashShare > 0 && (
                  <div className="bg-neutral-800 transition-all" style={{ width: `${cashShare}%` }} />
                )}
                {grossTotal > 0 && totalPending > 0 && (
                  <div
                    className="bg-amber-400 transition-all"
                    style={{ width: `${Math.max(0, 100 - upiShare - cashShare)}%` }}
                  />
                )}
              </div>
            </div>
          </section>

          <div className="bg-white rounded-xl border border-line shadow-card w-full">
            <div className="px-4 py-2.5 border-b border-neutral-100 flex flex-wrap items-center justify-between gap-2.5 bg-neutral-50/60 rounded-t-xl">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-neutral-800">
                  {filteredTransactions.length} {filteredTransactions.length === 1 ? 'record' : 'records'}
                </span>
                {activeTab !== 'all' && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-neutral-200 bg-white px-2.5 py-0.5 text-[11px] font-medium text-neutral-700">
                    {activeTab === 'pending' ? 'Awaiting payment' : 'Settled'}
                    <button
                      type="button"
                      aria-label="Clear status filter"
                      onClick={() => setActiveTab('all')}
                      className="text-neutral-400 hover:text-neutral-800"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </span>
                )}
                {methodFilter !== 'all' && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-neutral-200 bg-white px-2.5 py-0.5 text-[11px] font-medium text-neutral-700">
                    {methodFilter}
                    <button
                      type="button"
                      aria-label="Clear method filter"
                      onClick={() => setMethodFilter('all')}
                      className="text-neutral-400 hover:text-neutral-800"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </span>
                )}
              </div>

              <div className="flex items-center gap-2 w-full sm:w-auto">
                <div className="flex h-8 flex-1 items-center gap-2 rounded-lg border border-neutral-200 bg-white px-2.5 focus-within:border-neutral-400 sm:w-64 sm:flex-initial">
                  <Search className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                  <input
                    type="text"
                    placeholder="Search patient, phone, date..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="w-full bg-transparent text-xs text-neutral-900 outline-none placeholder:text-neutral-400"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      aria-label="Clear search"
                      onClick={() => setSearchQuery('')}
                      className="shrink-0 text-neutral-400 hover:text-neutral-700"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>

                <div className="relative" ref={filterRef}>
                  <button
                    type="button"
                    aria-label="Filter revenue records"
                    aria-expanded={filterOpen}
                    aria-haspopup="dialog"
                    title="Filter records"
                    onClick={() => setFilterOpen((o) => !o)}
                    className={`relative flex h-8 w-8 items-center justify-center rounded-lg border transition-colors ${
                      activeFilterCount > 0
                        ? 'border-neutral-900 bg-neutral-900 text-white'
                        : 'border-neutral-200 bg-white text-neutral-600 hover:bg-neutral-50 hover:text-neutral-900'
                    }`}
                  >
                    <SlidersHorizontal className="h-3.5 w-3.5" />
                    {activeFilterCount > 0 && (
                      <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-brand-600 px-1 text-[10px] font-bold text-white tabular-nums">
                        {activeFilterCount}
                      </span>
                    )}
                  </button>

                  {filterOpen && (
                    <div
                      role="dialog"
                      aria-label="Filter revenue records"
                      className="absolute right-0 z-30 mt-2 w-72 rounded-xl border border-line bg-white p-3.5 shadow-lg"
                    >
                      <div className="mb-3 flex items-center justify-between">
                        <span className="text-xs font-semibold text-neutral-900">Filter Records</span>
                        {activeFilterCount > 0 && (
                          <button
                            type="button"
                            onClick={() => {
                              setActiveTab('all');
                              setMethodFilter('all');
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
                            Payment Status
                          </p>
                          <div className="space-y-1">
                            {[
                              ['all', `All records (${transactions.length})`],
                              ['pending', `Awaiting payment (${pendingCount})`],
                              ['settled', `Settled (${settledCount})`],
                            ].map(([val, label]) => (
                              <button
                                key={val}
                                type="button"
                                onClick={() => setActiveTab(val as 'all' | 'pending' | 'settled')}
                                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition-colors ${
                                  activeTab === val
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
                            Payment Method
                          </p>
                          <div className="grid grid-cols-3 gap-1 rounded-lg bg-neutral-100 p-0.5">
                            {(['all', 'UPI', 'Cash'] as const).map((method) => (
                              <button
                                key={method}
                                type="button"
                                onClick={() => setMethodFilter(method)}
                                className={`rounded-md py-1 text-[11px] font-medium transition-colors ${
                                  methodFilter === method
                                    ? 'bg-white text-neutral-950 shadow-2xs'
                                    : 'text-neutral-600 hover:text-neutral-900'
                                }`}
                              >
                                {method === 'all' ? 'All' : method}
                              </button>
                            ))}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>

            <div className="hidden md:grid grid-cols-12 gap-4 px-5 py-2.5 bg-neutral-50/70 border-b border-line text-[11px] font-semibold uppercase tracking-wider text-neutral-400">
              <div className="col-span-4">Patient</div>
              <div className="col-span-2">Visit</div>
              <div className="col-span-2">Status</div>
              <div className="col-span-2 text-right">Amount</div>
              <div className="col-span-2 text-right">Actions</div>
            </div>

            <div className="divide-y divide-neutral-100">
              {filteredTransactions.map((tx) => {
                const isSettled = tx.status === 'settled';
                const isPending = tx.status === 'pending' && checkedInVisitIds.has(tx.id);
                const canBill = isSettled || checkedInVisitIds.has(tx.id);
                const sourceLabel =
                  tx.source === 'ai_voice' ? 'Voice AI' : tx.source === 'walk_in' ? 'Walk-in' : 'Appointment';

                return (
                  <div
                    key={tx.id}
                    className="px-5 py-3.5 transition-colors hover:bg-neutral-50/70 flex flex-col md:grid md:grid-cols-12 md:items-center gap-3 md:gap-4"
                  >
                    <div className="col-span-4 min-w-0">
                      <div className="flex items-center gap-2">
                        <p className="font-semibold text-[13px] text-neutral-900 truncate">
                          {tx.patient_name}
                        </p>
                        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-neutral-400 shrink-0">
                          {tx.source === 'ai_voice' && <Sparkles className="w-3 h-3 text-emerald-600" />}
                          {sourceLabel}
                        </span>
                      </div>
                      <p className="mt-0.5 font-mono text-[11px] text-neutral-400 truncate">
                        {tx.patient_phone || 'No phone'}
                      </p>
                    </div>

                    <div className="col-span-2 min-w-0">
                      <p className="text-xs font-medium text-neutral-800 tabular-nums">
                        {tx.appointment_time || 'Clinic'}
                      </p>
                      <p className="mt-0.5 text-[11px] text-neutral-400 tabular-nums">
                        {tx.appointment_date}
                      </p>
                    </div>

                    <div className="col-span-2 min-w-0">
                      {isSettled ? (
                        <div>
                          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-800">
                            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                            Paid · {tx.payment_method}
                          </span>
                          {tx.collected_at && (
                            <p className="mt-0.5 text-[11px] text-neutral-400 tabular-nums">
                              {tx.collected_at}
                            </p>
                          )}
                        </div>
                      ) : !canBill ? (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-500">
                          <span className="h-1.5 w-1.5 rounded-full bg-neutral-300" />
                          {visitsLoading ? 'Checking arrival…' : visitsError ? 'Unavailable' : 'Awaiting check-in'}
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-amber-800">
                          <span className="h-1.5 w-1.5 rounded-full bg-amber-500 animate-pulse" />
                          Awaiting payment
                        </span>
                      )}
                    </div>

                    <div className="col-span-2 md:text-right">
                      {canBill ? (
                        <button
                          type="button"
                          onClick={() => setBillModalTx(tx)}
                          className="group inline-flex flex-col items-start md:items-end text-left md:text-right cursor-pointer"
                          title="View or edit bill breakdown"
                        >
                          <span
                            className={`text-[13px] font-semibold tabular-nums underline-offset-2 group-hover:underline ${
                              isSettled ? 'text-neutral-950' : 'text-amber-900'
                            }`}
                          >
                            {money(tx.fee_amount)}
                          </span>
                          <span className="mt-0.5 text-[11px] text-neutral-400 group-hover:text-neutral-700 transition-colors">
                            {tx.bill_items && tx.bill_items.length > 0
                              ? `${tx.bill_items.length} ${tx.bill_items.length === 1 ? 'item' : 'items'} · View bill`
                              : 'View bill'}
                          </span>
                        </button>
                      ) : (
                        <>
                          <p className="text-[13px] font-semibold tabular-nums text-amber-900">
                            {money(tx.fee_amount)}
                          </p>
                          <p className="mt-0.5 text-[11px] text-neutral-400">Estimated</p>
                        </>
                      )}
                    </div>

                    <div className="col-span-2 flex items-center md:justify-end gap-1.5">
                      {canBill ? (
                        isSettled ? (
                          <button
                            type="button"
                            onClick={() => setReceiptModalTx(tx)}
                            className="ds-btn ds-btn-sm ds-btn-secondary h-7 px-2.5 text-[11px]"
                            title="Print / Download receipt"
                          >
                            <Printer className="w-3 h-3 text-neutral-500" />
                            <span>Receipt</span>
                          </button>
                        ) : (
                          <>
                            <button
                              type="button"
                              disabled={collectingKey?.startsWith(`${tx.id}-`)}
                              onClick={() =>
                                setPendingCollection({
                                  appointmentId: tx.id,
                                  method: 'Cash',
                                  patientName: tx.patient_name,
                                  amount: tx.fee_amount,
                                })
                              }
                              className="ds-btn ds-btn-sm ds-btn-secondary h-7 px-2.5 text-[11px]"
                            >
                              {collectingKey === `${tx.id}-Cash` ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <Banknote className="w-3 h-3 text-neutral-500" />
                              )}
                              <span>Cash</span>
                            </button>

                            <button
                              type="button"
                              disabled={collectingKey?.startsWith(`${tx.id}-`)}
                              onClick={() =>
                                setPendingCollection({
                                  appointmentId: tx.id,
                                  method: 'UPI',
                                  patientName: tx.patient_name,
                                  amount: tx.fee_amount,
                                })
                              }
                              className="ds-btn ds-btn-sm ds-btn-primary h-7 px-2.5 text-[11px]"
                            >
                              {collectingKey === `${tx.id}-UPI` ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <QrCode className="w-3 h-3" />
                              )}
                              <span>UPI</span>
                            </button>
                          </>
                        )
                      ) : (
                        <span className="text-[11px] text-neutral-400">After check-in</span>
                      )}
                    </div>
                  </div>
                );
              })}

              {filteredTransactions.length === 0 && (
                <div className="py-12 text-center text-xs text-neutral-500 flex flex-col items-center justify-center gap-1.5">
                  <Receipt className="mb-2 h-10 w-10 rounded-xl border border-line bg-white p-2.5 text-neutral-500 shadow-xs" />
                  <p className="font-semibold text-neutral-800">
                    {activeTab === 'pending'
                      ? 'No pending receivables'
                      : activeTab === 'settled'
                      ? 'No settled payments found'
                      : 'No transaction records found'}
                  </p>
                  <p className="text-neutral-400 text-[11px]">
                    {activeTab === 'pending'
                      ? 'No checked-in visits are awaiting payment in this view.'
                      : 'Adjust the period or filter options to view records.'}
                  </p>
                </div>
              )}
            </div>
          </div>

          <ActionConfirmModal
            isOpen={!!pendingCollection}
            title={pendingCollection?.method === 'Cash' ? 'Confirm Cash Collection' : 'Confirm UPI Settlement'}
            description={`Record ${money(pendingCollection?.amount ?? 0)} as collected via ${pendingCollection?.method} for ${pendingCollection?.patientName}? This records the fee as collected and updates today's collection total.`}
            confirmLabel={pendingCollection?.method === 'Cash' ? 'Confirm Cash Received' : 'Confirm UPI Verified'}
            variant={pendingCollection?.method === 'Cash' ? 'amber' : 'emerald'}
            isSubmitting={Boolean(collectingKey && pendingCollection && collectingKey.startsWith(`${pendingCollection.appointmentId}-`))}
            onConfirm={() => {
              if (pendingCollection) {
                handleCollect(pendingCollection.appointmentId, pendingCollection.method);
              }
            }}
            onClose={() => {
              if (!collectingKey) {
                setPendingCollection(null);
              }
            }}
          />

          {billModalTx && (
            <QuickBillModal
              isOpen={Boolean(billModalTx)}
              onClose={() => setBillModalTx(null)}
              appointmentId={billModalTx.id}
              patientName={billModalTx.patient_name}
              patientPhone={billModalTx.patient_phone}
              initialFee={billModalTx.fee_amount}
              initialPaymentStatus={billModalTx.status === 'settled' ? 'paid' : 'pending'}
              initialPaymentMethod={billModalTx.payment_method}
              initialBillItems={billModalTx.bill_items || []}
              onCollect={async (payload) => {
                await collectFeeMutation.mutateAsync({
                  appointmentId: billModalTx.id,
                  paymentMethod: payload.paymentMethod,
                  paymentStatus: payload.paymentStatus,
                  fee: payload.fee,
                  billItems: payload.billItems,
                });
                refetch();
              }}
              isSubmitting={collectFeeMutation.isPending}
            />
          )}

          {receiptModalTx && (
            <PrintableReceiptModal
              isOpen={Boolean(receiptModalTx)}
              onClose={() => setReceiptModalTx(null)}
              appointmentId={receiptModalTx.id}
              patientName={receiptModalTx.patient_name}
              patientPhone={receiptModalTx.patient_phone}
              fee={receiptModalTx.fee_amount}
              paymentMethod={receiptModalTx.payment_method}
              paymentStatus={receiptModalTx.status === 'settled' ? 'paid' : 'pending'}
              billItems={receiptModalTx.bill_items || []}
              collectedAt={receiptModalTx.collected_at || undefined}
            />
          )}

          <DailyReconciliationModal
            isOpen={isReconOpen}
            onClose={() => setIsReconOpen(false)}
            orgId={orgId}
          />
        </>
      )}
    </div>
  );
}
