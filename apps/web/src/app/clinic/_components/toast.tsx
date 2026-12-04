'use client';

import React, { useEffect, useState } from 'react';
import { CheckCircle2, Loader2, XCircle, X } from 'lucide-react';

type ToastKind = 'pending' | 'success' | 'error';

interface ToastItem {
  id: string;
  kind: ToastKind;
  message: string;
  createdAt: number;
}

let toasts: ToastItem[] = [];
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach(l => l());
}

export function pushToast(message: string, kind: ToastKind = 'success', opts?: { id?: string; autoDismissMs?: number }): string {
  const id = opts?.id ?? `t-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  const existing = toasts.find(t => t.id === id);
  const next: ToastItem = { id, kind, message, createdAt: Date.now() };
  toasts = existing ? toasts.map(t => (t.id === id ? next : t)) : [...toasts, next];
  emit();
  const autoMs = opts?.autoDismissMs ?? (kind === 'pending' ? 0 : kind === 'error' ? 6000 : 3500);
  if (autoMs > 0) {
    setTimeout(() => dismissToast(id), autoMs);
  }
  return id;
}

function dismissToast(id: string) {
  const before = toasts.length;
  toasts = toasts.filter(t => t.id !== id);
  if (toasts.length !== before) emit();
}

export function resolveToast(id: string, message: string, kind: Exclude<ToastKind, 'pending'>) {
  pushToast(message, kind, { id });
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getSnapshot() {
  return toasts;
}

export function ToastHost() {
  const [items, setItems] = useState<ToastItem[]>(toasts);

  useEffect(() => subscribe(() => setItems(getSnapshot())), []);

  if (!items.length) return null;

  return (
    <div className="pointer-events-none fixed inset-x-0 top-4 z-[60] flex flex-col items-center gap-2 px-4 sm:top-6">
      {items.map(toast => (
        <div
          key={toast.id}
          role={toast.kind === 'error' ? 'alert' : 'status'}
          className={`pointer-events-auto flex min-w-[260px] max-w-sm items-center gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm font-medium shadow-pop backdrop-blur ${
            toast.kind === 'success'
              ? 'border-emerald-200 bg-emerald-50/95 text-emerald-900'
              : toast.kind === 'error'
                ? 'border-rose-200 bg-rose-50/95 text-rose-900'
                : 'border-neutral-200 bg-white/95 text-ink'
          }`}
        >
          {toast.kind === 'success' && <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />}
          {toast.kind === 'error' && <XCircle className="h-4 w-4 shrink-0 text-rose-600" />}
          {toast.kind === 'pending' && <Loader2 className="h-4 w-4 shrink-0 animate-spin text-neutral-500" />}
          <span className="flex-1 leading-snug">{toast.message}</span>
          <button
            type="button"
            aria-label="Dismiss"
            onClick={() => dismissToast(toast.id)}
            className="shrink-0 rounded-md p-0.5 text-neutral-400 transition-colors hover:text-ink"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
}
