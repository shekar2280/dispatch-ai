'use client';

import React, { useEffect, useRef, useState } from 'react';
import { X, Plus, Banknote, QrCode, Loader2, ReceiptText, Check, User, ChevronDown } from 'lucide-react';
import { BillItem } from '../types';
import { useClinicStore } from '../store';
import { useClinicBillingCatalogQuery } from '../_hooks/useClinicQueries';
import { AppointmentTimeline } from './AppointmentTimeline';

interface QuickBillModalProps {
  isOpen: boolean;
  onClose: () => void;
  appointmentId?: string | null;
  patientName: string;
  patientPhone?: string;
  initialFee?: number;
  initialPaymentStatus?: 'paid' | 'pending';
  initialPaymentMethod?: string | null;
  initialBillItems?: BillItem[];
  initialAmountPaid?: number;
  paymentReceipts?: Array<{ id: string; amount: number; method: string; reference?: string | null; received_at: string; received_by_name?: string | null }>;
  onCollect: (payload: {
    paymentMethod?: 'UPI' | 'Cash';
    paymentStatus: 'paid' | 'pending';
    fee: number;
    billItems: BillItem[];
    amountReceived?: number;
    reference?: string;
    idempotencyKey?: string;
    adjustmentReason?: string;
  }) => Promise<void>;
  isSubmitting?: boolean;
}

export default function QuickBillModal({ isOpen, onClose, appointmentId, patientName, patientPhone, initialFee, initialBillItems = [], initialAmountPaid = 0, initialPaymentStatus, paymentReceipts = [], onCollect, isSubmitting = false }: QuickBillModalProps) {
  const orgId = useClinicStore(s => s.orgId);
  const { data: catalog } = useClinicBillingCatalogQuery(orgId);
  const [fee, setFee] = useState('');
  const [items, setItems] = useState<BillItem[]>([]);
  const [name, setName] = useState('');
  const [price, setPrice] = useState('');
  const [category, setCategory] = useState<'medicine' | 'procedure' | 'other'>('medicine');
  const [saving, setSaving] = useState<'Cash' | 'UPI' | null>(null);
  const [error, setError] = useState('');
  const [adding, setAdding] = useState(false);
  const submission = useRef<{ fingerprint: string; key: string } | undefined>(undefined);

  const prevOpenRef = useRef(false);

  useEffect(() => {
    const justOpened = isOpen && !prevOpenRef.current;
    prevOpenRef.current = isOpen;

    if (!justOpened) return;

    const consultation = initialBillItems.find(item => item.category === 'consultation');
    setFee(String(consultation?.amount ?? initialFee ?? catalog?.consultation_fee ?? ''));
    setItems(initialBillItems.filter(item => item.category !== 'consultation'));
    setName(''); setPrice(''); setAdding(false); setError(''); setSaving(null); submission.current = undefined;
  }, [catalog?.consultation_fee, initialBillItems, initialFee, isOpen]);

  const consultationFee = Number(fee);
  const total = consultationFee + items.reduce((sum, item) => sum + item.amount, 0);
  const paid = initialPaymentStatus === 'paid';
  const busy = isSubmitting || !!saving;
  const currency = catalog?.currency_symbol || '';
  const field = 'ds-input h-10';

  const addItem = (event: React.FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !price.trim() || !Number.isFinite(Number(price)) || Number(price) < 0) return;
    setItems(previous => [...previous, { name: name.trim(), amount: Number(price), unit_price: Number(price), quantity: 1, category }]);
    setName(''); setPrice('');
  };

  const collect = async (method: 'Cash' | 'UPI') => {
    if (busy || paid) return;
    if (!currency || !fee.trim() || !Number.isFinite(total) || consultationFee < 0 || total < initialAmountPaid) { setError('Check the consultation fee and charges.'); return; }
    setSaving(method); setError('');
    const billItems = [{ name: initialBillItems.find(item => item.category === 'consultation')?.name || 'Consultation', category: 'consultation', amount: consultationFee }, ...items];
    const amountReceived = Math.round((total - initialAmountPaid) * 100) / 100;
    const payload = { paymentMethod: amountReceived > 0 ? method : undefined, paymentStatus: 'paid' as const, fee: total, billItems, amountReceived: amountReceived > 0 ? amountReceived : undefined, adjustmentReason: initialBillItems.length ? 'Charges confirmed at reception' : undefined };
    const fingerprint = JSON.stringify(payload);
    const key = submission.current?.fingerprint === fingerprint ? submission.current.key : crypto.randomUUID();
    submission.current = { fingerprint, key };
    try { await onCollect({ ...payload, idempotencyKey: key }); onClose(); }
    catch (err: any) { const detail = err?.data?.detail ?? err?.response?.data?.detail; setError(typeof detail === 'string' ? detail : detail?.message || err?.message || 'Unable to save payment. Try again.'); }
    finally { setSaving(null); }
  };

  if (!isOpen) return null;

  return (
    <div className="ds-overlay z-50 flex items-end justify-center p-0 sm:items-center sm:p-6">
      <div role="dialog" aria-modal="true" aria-labelledby="bill-title" className="ds-dialog flex max-h-[calc(100dvh-1rem)] w-full max-w-3xl animate-pop-in flex-col overflow-hidden rounded-b-none sm:max-h-[calc(100dvh-3rem)] sm:rounded-b-3xl">
        <header className="flex items-center gap-3 border-b border-line px-5 py-4 sm:px-6">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 ring-1 ring-brand-100"><ReceiptText className="h-5 w-5 text-brand-600" /></div>
          <h2 id="bill-title" className="flex-1 font-display text-lg font-semibold tracking-[-0.02em] text-ink">{paid ? 'Paid bill' : 'Create bill'}</h2>
          <button type="button" aria-label="Close bill" disabled={busy} onClick={onClose} className="ds-icon-btn"><X className="h-4 w-4" /></button>
        </header>
        <div className="min-h-0 overflow-y-auto sm:grid sm:grid-cols-[minmax(0,1fr)_248px]">
          <div className="px-5 py-5 sm:px-6">
            <div className="mb-5 flex items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand-50 text-sm font-semibold text-brand-700">{patientName.trim().slice(0, 1).toUpperCase()}</div>
              <div className="min-w-0"><div className="break-words text-sm font-semibold text-ink">{patientName}</div><div className="mt-0.5 font-mono text-xs text-neutral-500">{patientPhone || 'Patient'}</div></div>
            </div>
            <div className="grid grid-cols-[minmax(0,1fr)_44px_96px] gap-2 rounded-lg bg-neutral-100 px-3 py-2 text-[11px] font-semibold uppercase tracking-[0.1em] text-neutral-500"><span>Item</span><span className="text-center">Qty</span><span className="text-right">Amount</span></div>
            <div className="grid grid-cols-[minmax(0,1fr)_44px_96px] items-center gap-2 border-b border-ink/[0.08] py-4 pl-2">
              <label htmlFor="bill-consultation" className="text-[13px] font-semibold text-ink">Consultation fee</label><span className="text-center text-xs text-neutral-500">1</span>
              <div className="flex items-center rounded-lg border border-neutral-200 bg-white px-2 text-xs transition focus-within:border-brand-500 focus-within:ring-4 focus-within:ring-brand-500/15"><span className="text-neutral-500">{currency}</span><input id="bill-consultation" aria-label="Consultation fee" type="number" min="0" step="0.01" disabled={paid || busy} value={fee} onChange={e => setFee(e.target.value)} className="h-9 w-full min-w-0 bg-transparent text-right font-mono text-[13px] font-semibold text-ink outline-none focus-visible:outline-none" /></div>
            </div>
            {items.map((item, index) => <div key={index} className="grid grid-cols-[minmax(0,1fr)_44px_96px] items-center gap-2 border-b border-ink/[0.08] py-3 pl-2">
              <div className="min-w-0"><div className="break-words text-[13px] font-semibold text-ink">{item.name}</div>{!paid && <button type="button" disabled={busy} aria-label={`Remove ${item.name}`} onClick={() => setItems(previous => previous.filter((_, i) => i !== index))} className="mt-1 text-[11px] text-neutral-500 hover:text-rose-600 font-medium">Remove</button>}</div>
              <input aria-label={`Quantity for ${item.name}`} type="number" min="1" step="1" disabled={paid || busy} value={item.quantity || 1} onChange={e => { const quantity = Math.max(1, Math.floor(Number(e.target.value) || 1)); setItems(previous => previous.map((line, i) => i === index ? { ...line, quantity, amount: (line.unit_price ?? line.amount / (line.quantity || 1)) * quantity } : line)); }} className="h-9 w-full rounded-lg border border-neutral-200 bg-white text-center font-mono text-xs font-semibold text-ink outline-none focus:border-brand-500 focus:ring-4 focus:ring-brand-500/15" />
              <span className="pr-2 text-right font-mono text-[13px] font-semibold tabular-nums text-ink">{currency}{item.amount.toFixed(2)}</span>
            </div>)}
            {!paid && <div className="mt-4">
              {!adding ? <button type="button" disabled={busy} onClick={() => setAdding(true)} className="flex cursor-pointer items-center gap-2 rounded-lg py-2 text-[13px] font-semibold text-brand-600 transition-colors hover:text-brand-800"><Plus className="h-4 w-4" />Add medicine or charge</button> : <form onSubmit={addItem} className="ds-inset space-y-3 p-3">
                <div className="flex items-center justify-between"><span className="text-[11px] font-semibold text-ink">New item</span><button type="button" aria-label="Close new item" onClick={() => { setAdding(false); setName(''); setPrice(''); }} className="p-1 text-neutral-500 hover:text-ink"><X className="h-3.5 w-3.5" /></button></div>
                <input autoFocus aria-label="Item name" disabled={busy} placeholder="Medicine or charge name" value={name} onChange={e => setName(e.target.value)} className={field} />
                <div className="grid grid-cols-2 gap-2">
                  <div className="relative">
                    <select aria-label="Item category" disabled={busy} value={category} onChange={e => setCategory(e.target.value as typeof category)} className={`${field} w-full appearance-none pr-9`}>
                      <option value="medicine">Medicine</option>
                      <option value="procedure">Procedure</option>
                      <option value="other">Other</option>
                    </select>
                    <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
                  </div>
                  <input aria-label="Item price" disabled={busy} type="number" min="0" step="0.01" placeholder="Amount" value={price} onChange={e => setPrice(e.target.value)} className={field} />
                </div>
                <button type="submit" disabled={busy || !name.trim() || !price.trim()} className="ds-btn ds-btn-secondary h-9 w-full"><Plus className="h-3.5 w-3.5" />Add item</button>
              </form>}
              {!!catalog?.billing_catalog.length && <div className="mt-3 flex flex-wrap gap-2">{catalog.billing_catalog.map(item => <button type="button" key={item.id} disabled={busy} onClick={() => setItems(previous => [...previous, { id: item.id, name: item.name, category: item.category, amount: item.unit_price, unit_price: item.unit_price, quantity: 1 }])} className="inline-flex items-center gap-1 rounded-full border border-neutral-200 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-600 transition-colors hover:border-brand-400 hover:bg-brand-50 hover:text-brand-800"><Plus className="h-3 w-3" />{item.name}</button>)}</div>}
            </div>}
          </div>
          <aside className="flex flex-col border-t border-line bg-neutral-50 p-5 sm:border-l sm:border-t-0">
            {appointmentId && (
              <div className="mb-5">
                <div className="ds-eyebrow mb-2">Visit activity</div>
                <AppointmentTimeline appointmentId={appointmentId} compact />
              </div>
            )}
            {paymentReceipts.length > 0 && (
              <div className="mb-5">
                <div className="ds-eyebrow mb-2">Receipts</div>
                <ul className="space-y-1.5 text-[11px]">
                  {paymentReceipts.map((receipt) => {
                    const when = receipt.received_at
                      ? new Date(receipt.received_at).toLocaleString(undefined, {
                          day: 'numeric',
                          month: 'short',
                          hour: '2-digit',
                          minute: '2-digit',
                        })
                      : '';
                    return (
                      <li key={receipt.id} className="rounded-lg border border-neutral-200 bg-white px-2.5 py-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-semibold text-neutral-900 tabular-nums">
                            {currency}{receipt.amount.toFixed(2)}
                          </span>
                          <span className="text-neutral-500">{receipt.method}</span>
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1 text-neutral-500">
                          <User className="w-2.5 h-2.5" />
                          <span className="font-medium text-neutral-700">
                            {receipt.received_by_name || 'Reception'}
                          </span>
                          <span className="text-neutral-400">·</span>
                          <span className="font-mono text-neutral-500">{when}</span>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
            <div className="ds-eyebrow">Bill summary</div>
            <div className="mt-4 space-y-2.5 text-[13px] text-neutral-600"><div className="flex justify-between gap-2 font-medium"><span>Consultation</span><span className="tabular-nums text-ink font-semibold">{currency}{Number.isFinite(consultationFee) ? consultationFee.toFixed(2) : '0.00'}</span></div>{items.length > 0 && <div className="flex justify-between gap-2 font-medium"><span>Other charges</span><span className="tabular-nums text-ink font-semibold">{currency}{items.reduce((sum, item) => sum + item.amount, 0).toFixed(2)}</span></div>}</div>
            <div className="mb-6 mt-4 border-t border-dashed border-neutral-300 pt-4"><div className="text-xs font-semibold text-neutral-500">Total</div><div className="ds-metric mt-1.5 text-[28px]">{currency}{Number.isFinite(total) ? total.toFixed(2) : '0.00'}</div></div>
            <div className="mt-auto space-y-2">
              {paid ? <><div className="ds-banner ds-banner-success mb-3 items-center py-2"><Check className="h-4 w-4" />Paid</div><button type="button" onClick={onClose} className="ds-btn ds-btn-ink w-full">Done</button></> : <>
                <div className="mb-2 text-xs font-semibold text-neutral-500">Confirm payment</div>
                <button type="button" disabled={busy || !currency || !fee.trim() || !!name.trim() || !!price.trim()} onClick={() => collect('UPI')} className="ds-btn ds-btn-primary w-full">{saving === 'UPI' ? <Loader2 className="h-4 w-4 animate-spin" /> : <QrCode className="h-4 w-4" />}Paid by UPI</button>
                <button type="button" disabled={busy || !currency || !fee.trim() || !!name.trim() || !!price.trim()} onClick={() => collect('Cash')} className="ds-btn ds-btn-secondary w-full">{saving === 'Cash' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Banknote className="h-4 w-4 text-brand-600" />}Paid by cash</button>
              </>}
              {error && <div role="alert" className="ds-banner ds-banner-error p-2.5 text-xs">{error}</div>}
            </div>
          </aside>
        </div>
      </div>
    </div>
  );
}
