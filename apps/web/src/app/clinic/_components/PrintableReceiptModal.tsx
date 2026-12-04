'use client';

import React, { useState } from 'react';
import {
  X,
  Printer,
  Download,
  FileText,
  Receipt,
  CheckCircle2,
  Building2,
  Clock,
  CreditCard,
} from 'lucide-react';
import { useMoneyFormatter } from '../_hooks/useMoneyFormatter';
import { BillItem } from '../types';
import { httpClient } from '@/lib/api/httpClient';

interface PrintableReceiptModalProps {
  isOpen: boolean;
  onClose: () => void;
  appointmentId: string;
  clinicName?: string;
  clinicAddress?: string;
  clinicPhone?: string;
  patientName: string;
  patientPhone?: string;
  doctorName?: string;
  doctorSpecialization?: string;
  fee: number;
  paymentMethod?: string | null;
  paymentStatus?: string;
  billItems?: BillItem[];
  collectedAt?: string;
  reference?: string | null;
}

export default function PrintableReceiptModal({
  isOpen,
  onClose,
  appointmentId,
  clinicName = 'Medical Practice',
  clinicAddress = 'Healthcare Centre',
  clinicPhone,
  patientName,
  patientPhone,
  doctorName,
  doctorSpecialization,
  fee,
  paymentMethod = 'Cash',
  paymentStatus = 'paid',
  billItems = [],
  collectedAt,
  reference,
}: PrintableReceiptModalProps) {
  const money = useMoneyFormatter();
  const [format, setFormat] = useState<'thermal' | 'a4'>('thermal');
  const [downloading, setDownloading] = useState(false);

  if (!isOpen) return null;

  const receiptNo = `REC-${appointmentId.slice(0, 8).toUpperCase()}`;
  const displayDate = collectedAt || new Date().toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });

  const items = billItems && billItems.length > 0 ? billItems : [
    { name: 'Consultation Fee', amount: fee, quantity: 1, unit_price: fee },
  ];

  const totalCalculated = items.reduce((acc, it) => acc + (it.amount || 0), 0) || fee;

  const handlePrint = () => {
    window.print();
  };

  const handleDownloadPdf = async () => {
    const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL || process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
    const pdfUrl = `${apiBase}/api/v1/appointments/${appointmentId}/receipt/pdf`;
    try {
      setDownloading(true);
      const { createClient } = await import('@/lib/supabase/client');
      const { data } = await createClient().auth.getSession();
      const token = data.session?.access_token;
      const response = await fetch(pdfUrl, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!response.ok) {
        throw new Error(`Failed to download receipt (${response.status})`);
      }
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `receipt_${appointmentId.slice(0, 8)}.pdf`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
    } catch {
      window.open(pdfUrl, '_blank');
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-neutral-200 bg-white shadow-2xl">
        <header className="flex items-center justify-between border-b border-neutral-200 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600 ring-1 ring-emerald-100">
              <Receipt className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-neutral-900">Payment Receipt & Invoice</h2>
              <span className="font-mono text-xs text-neutral-400">{receiptNo}</span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="flex rounded-lg border border-neutral-200 bg-neutral-100 p-0.5 text-xs font-semibold">
              <button
                type="button"
                onClick={() => setFormat('thermal')}
                className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 transition ${
                  format === 'thermal'
                    ? 'bg-white text-neutral-900 shadow-xs'
                    : 'text-neutral-500 hover:text-neutral-800'
                }`}
              >
                <Printer className="h-3.5 w-3.5" />
                <span>Thermal (80mm)</span>
              </button>
              <button
                type="button"
                onClick={() => setFormat('a4')}
                className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 transition ${
                  format === 'a4'
                    ? 'bg-white text-neutral-900 shadow-xs'
                    : 'text-neutral-500 hover:text-neutral-800'
                }`}
              >
                <FileText className="h-3.5 w-3.5" />
                <span>A4 Invoice</span>
              </button>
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

        <div className="flex-1 overflow-y-auto bg-neutral-100/60 p-6">
          {format === 'thermal' ? (
            <div className="mx-auto w-[320px] rounded-lg border border-neutral-300 bg-white p-5 font-mono text-xs shadow-md print:m-0 print:w-full print:border-none print:p-0 print:shadow-none">
              <div className="text-center">
                <h3 className="text-sm font-bold uppercase tracking-wider text-neutral-900">{clinicName}</h3>
                <p className="mt-0.5 text-[11px] text-neutral-600">{clinicAddress}</p>
                {clinicPhone && <p className="text-[11px] text-neutral-600">Ph: {clinicPhone}</p>}
              </div>

              <div className="my-3 border-b border-dashed border-neutral-400" />

              <div className="space-y-1 text-[11px]">
                <div className="flex justify-between">
                  <span className="text-neutral-500">Receipt #:</span>
                  <span className="font-semibold text-neutral-900">{receiptNo}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-neutral-500">Date/Time:</span>
                  <span className="text-neutral-900">{displayDate}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-neutral-500">Patient:</span>
                  <span className="font-semibold text-neutral-900">{patientName}</span>
                </div>
                {patientPhone && (
                  <div className="flex justify-between">
                    <span className="text-neutral-500">Phone:</span>
                    <span className="text-neutral-900">{patientPhone}</span>
                  </div>
                )}
                {doctorName && (
                  <div className="flex justify-between">
                    <span className="text-neutral-500">Doctor:</span>
                    <span className="text-neutral-900">Dr. {doctorName}</span>
                  </div>
                )}
              </div>

              <div className="my-3 border-b border-dashed border-neutral-400" />

              <div className="space-y-1.5 text-[11px]">
                <div className="flex justify-between font-bold text-neutral-700">
                  <span>Item</span>
                  <span>Amount</span>
                </div>
                {items.map((it, idx) => (
                  <div key={idx} className="flex justify-between text-neutral-800">
                    <span className="truncate pr-2">
                      {it.name} {it.quantity && it.quantity > 1 ? `x${it.quantity}` : ''}
                    </span>
                    <span className="shrink-0">
                      {money(it.amount)}
                    </span>
                  </div>
                ))}
              </div>

              <div className="my-3 border-b border-dashed border-neutral-400" />

              <div className="space-y-1 text-[11px]">
                <div className="flex justify-between font-bold text-neutral-900 text-xs">
                  <span>Total Paid:</span>
                  <span>
                    {money(totalCalculated)}
                  </span>
                </div>
                <div className="flex justify-between text-neutral-600">
                  <span>Payment Mode:</span>
                  <span className="font-semibold text-neutral-900 uppercase">{paymentMethod}</span>
                </div>
                {reference && (
                  <div className="flex justify-between text-[10px] text-neutral-500">
                    <span>Txn Ref:</span>
                    <span className="truncate pl-2">{reference}</span>
                  </div>
                )}
                <div className="flex justify-between text-neutral-600">
                  <span>Status:</span>
                  <span className="font-semibold text-emerald-700 uppercase">PAID</span>
                </div>
              </div>

              <div className="my-3 border-b border-dashed border-neutral-400" />

              <div className="text-center text-[10px] text-neutral-500 space-y-0.5">
                <p>Thank you for visiting!</p>
                <p>Wishing you speedy recovery.</p>
                <p className="mt-1 text-[9px]">Generated via Dispatch AI</p>
              </div>
            </div>
          ) : (
            <div className="mx-auto w-full max-w-xl rounded-xl border border-neutral-300 bg-white p-8 text-neutral-900 shadow-md">
              <div className="flex items-start justify-between border-b border-neutral-200 pb-5">
                <div>
                  <h3 className="text-lg font-bold text-neutral-900">{clinicName}</h3>
                  <p className="text-xs text-neutral-500">{clinicAddress}</p>
                  {clinicPhone && <p className="text-xs text-neutral-500">Ph: {clinicPhone}</p>}
                </div>
                <div className="text-right">
                  <span className="inline-block rounded-md bg-emerald-50 px-2.5 py-1 text-xs font-bold text-emerald-700 ring-1 ring-emerald-200">
                    PAID INVOICE
                  </span>
                  <p className="mt-1 font-mono text-xs font-semibold text-neutral-700">{receiptNo}</p>
                  <p className="text-[11px] text-neutral-400">{displayDate}</p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4 py-4 text-xs">
                <div className="rounded-lg bg-neutral-50 p-3">
                  <span className="font-bold text-neutral-500 uppercase tracking-wider text-[10px]">Patient</span>
                  <p className="mt-1 font-bold text-neutral-900">{patientName}</p>
                  <p className="font-mono text-neutral-600">{patientPhone || 'N/A'}</p>
                </div>
                <div className="rounded-lg bg-neutral-50 p-3">
                  <span className="font-bold text-neutral-500 uppercase tracking-wider text-[10px]">Consultant</span>
                  <p className="mt-1 font-bold text-neutral-900">{doctorName ? `Dr. ${doctorName}` : 'Attending Doctor'}</p>
                  <p className="text-neutral-600">{doctorSpecialization || 'General Practice'}</p>
                </div>
              </div>

              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-neutral-200 bg-neutral-50 text-neutral-600">
                    <th className="py-2.5 px-3 font-semibold">Service Description</th>
                    <th className="py-2.5 px-3 text-center font-semibold">Qty</th>
                    <th className="py-2.5 px-3 text-right font-semibold">Unit Price</th>
                    <th className="py-2.5 px-3 text-right font-semibold">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-100">
                  {items.map((it, idx) => (
                    <tr key={idx}>
                      <td className="py-2.5 px-3 font-medium text-neutral-900">{it.name}</td>
                      <td className="py-2.5 px-3 text-center font-mono text-neutral-600">{it.quantity || 1}</td>
                      <td className="py-2.5 px-3 text-right font-mono text-neutral-600">
                        {money((it.unit_price || it.amount))}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono font-semibold text-neutral-900">
                        {money(it.amount)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <div className="mt-4 flex justify-end border-t border-neutral-200 pt-4">
                <div className="w-52 space-y-1.5 text-xs">
                  <div className="flex justify-between text-neutral-600">
                    <span>Subtotal:</span>
                    <span className="font-mono">
                      {money(totalCalculated)}
                    </span>
                  </div>
                  <div className="flex justify-between font-bold text-neutral-900 text-sm">
                    <span>Total Paid:</span>
                    <span className="font-mono text-emerald-700">
                      {money(totalCalculated)}
                    </span>
                  </div>
                  <div className="flex justify-between text-[11px] text-neutral-500">
                    <span>Payment Method:</span>
                    <span className="font-semibold uppercase text-neutral-800">{paymentMethod}</span>
                  </div>
                </div>
              </div>
            </div>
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

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={downloading}
              onClick={handleDownloadPdf}
              className="flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3.5 py-2 text-xs font-semibold text-neutral-700 shadow-xs hover:bg-neutral-50"
            >
              <Download className="h-4 w-4 text-neutral-500" />
              <span>{downloading ? 'Downloading…' : 'Download PDF'}</span>
            </button>
            <button
              type="button"
              onClick={handlePrint}
              className="flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-emerald-500"
            >
              <Printer className="h-4 w-4" />
              <span>Print Receipt</span>
            </button>
          </div>
        </footer>
      </div>
    </div>
  );
}
