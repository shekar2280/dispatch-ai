'use client';

import React, { useEffect, useId, useRef, useState } from 'react';
import { ArrowDownRight, ArrowUpRight, Minus, X } from '@phosphor-icons/react';
import { ApiError } from '@/lib/api/httpClient';
import type { RangeKey } from '../_hooks/useAdminQueries';
import { RANGES } from '../_hooks/useAdminRange';
import { delta, pct } from '../_lib/format';
import type { Tone } from '../_lib/labels';

export const TONE_STYLES: Record<Tone, { pill: string; dot: string; text: string }> = {
  good: { pill: 'bg-[#E7F3EC] text-[#17694A]', dot: 'bg-[#1F8A5F]', text: 'text-[#17694A]' },
  warn: { pill: 'bg-[#F6EEDD] text-[#7F5E1C]', dot: 'bg-[#B98A2C]', text: 'text-[#7F5E1C]' },
  bad: { pill: 'bg-[#F8E6E3] text-[#9E3128]', dot: 'bg-[#C8433A]', text: 'text-[#9E3128]' },
  info: { pill: 'bg-[#E8EEFA] text-[#2F57A8]', dot: 'bg-[#3E6FD0]', text: 'text-[#2F57A8]' },
  muted: { pill: 'bg-[#F1EFEA] text-[#5A5650]', dot: 'bg-[#A8A299]', text: 'text-[#5A5650]' },
};

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ');
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <h1 className="font-display text-[26px] font-semibold leading-tight tracking-[-0.02em] text-ink">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-[13.5px] leading-relaxed text-neutral-500">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Panel({
  title,
  description,
  action,
  children,
  className,
  bodyClassName,
}: {
  title?: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={cx('min-w-0 rounded-[14px] border border-[#E8E4DC] bg-white', className)}>
      {(title || action) && (
        <header className="flex items-start justify-between gap-4 px-5 pb-1 pt-4">
          <div className="min-w-0">
            {title && <h2 className="text-[14px] font-semibold tracking-tight text-ink">{title}</h2>}
            {description && <p className="mt-0.5 text-[12.5px] text-neutral-500">{description}</p>}
          </div>
          {action && <div className="shrink-0">{action}</div>}
        </header>
      )}
      <div className={cx('px-5 pb-5 pt-3', bodyClassName)}>{children}</div>
    </section>
  );
}

export function Pill({ tone = 'muted', children, className }: { tone?: Tone; children: React.ReactNode; className?: string }) {
  return (
    <span
      className={cx(
        'inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11.5px] font-medium',
        TONE_STYLES[tone].pill,
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Dot({ tone, pulse = false }: { tone: Tone; pulse?: boolean }) {
  return (
    <span className="relative inline-flex h-2 w-2 shrink-0" aria-hidden="true">
      {pulse && (
        <span className={cx('absolute inset-0 rounded-full opacity-60 motion-safe:animate-ping', TONE_STYLES[tone].dot)} />
      )}
      <span className={cx('relative inline-flex h-2 w-2 rounded-full', TONE_STYLES[tone].dot)} />
    </span>
  );
}

export function Meter({
  used,
  limit,
  label,
  className,
}: {
  used: number;
  limit: number;
  label: string;
  className?: string;
}) {
  const value = pct(used, limit);
  const tone = value >= 100 ? '#C8433A' : value >= 80 ? '#B98A2C' : '#1A1A17';
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={limit}
      aria-valuenow={Math.min(used, limit)}
      className={cx('h-1.5 w-full overflow-hidden rounded-full bg-[#EEEBE4]', className)}
    >
      <div className="h-full rounded-full" style={{ width: `${Math.max(value, used > 0 ? 2 : 0)}%`, background: tone }} />
    </div>
  );
}

export function DeltaBadge({
  value,
  previous,
  higherIsBetter = true,
}: {
  value: number;
  previous: number;
  higherIsBetter?: boolean;
}) {
  const d = delta(value, previous);
  if (d.pct === null) return <span className="text-[11.5px] text-neutral-500">new this period</span>;
  const good = d.direction === 'flat' ? null : (d.direction === 'up') === higherIsBetter;
  const Icon = d.direction === 'up' ? ArrowUpRight : d.direction === 'down' ? ArrowDownRight : Minus;
  return (
    <span
      className={cx(
        'inline-flex items-center gap-0.5 text-[11.5px] font-medium tabular-nums',
        good === null ? 'text-neutral-500' : good ? 'text-[#17694A]' : 'text-[#9E3128]',
      )}
    >
      <Icon size={11} weight="bold" aria-hidden="true" />
      {Math.abs(d.pct).toFixed(Math.abs(d.pct) < 10 ? 1 : 0)}%
      <span className="sr-only">{d.direction === 'up' ? 'increase' : d.direction === 'down' ? 'decrease' : 'no change'}</span>
    </span>
  );
}

export function RangeControl({ value, onChange }: { value: RangeKey; onChange: (r: RangeKey) => void }) {
  return (
    <div role="radiogroup" aria-label="Time range" className="inline-flex rounded-lg border border-[#E8E4DC] bg-white p-0.5">
      {RANGES.map((r) => (
        <button
          key={r}
          type="button"
          role="radio"
          aria-checked={value === r}
          onClick={() => onChange(r)}
          className={cx(
            'h-7 rounded-md px-3 text-[12.5px] font-medium tabular-nums transition-colors',
            value === r ? 'bg-ink text-white' : 'text-neutral-600 hover:bg-[#F4F1EB] hover:text-ink',
          )}
        >
          {r === '24h' ? '24 hours' : r === '7d' ? '7 days' : '30 days'}
        </button>
      ))}
    </div>
  );
}

export function Empty({ title, body, action }: { title: string; body?: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#E2DDD3] px-6 py-10 text-center">
      <p className="text-[13.5px] font-medium text-ink">{title}</p>
      {body && <p className="mt-1 max-w-sm text-[12.5px] text-neutral-500">{body}</p>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('rounded-md bg-[#F1EEE8] motion-safe:animate-pulse', className)} />;
}

export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message =
    error instanceof ApiError ? error.message : error instanceof Error ? error.message : 'The request failed.';
  return (
    <div role="alert" className="flex items-center justify-between gap-3 rounded-xl border border-[#EBC9C3] bg-[#FBF1EF] px-4 py-3 text-[13px] text-[#8A2B23]">
      <span>Could not load this data: {message}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="font-medium underline underline-offset-2">
          Retry
        </button>
      )}
    </div>
  );
}

export function Button({
  variant = 'secondary',
  size = 'md',
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'ghost' | 'danger'; size?: 'sm' | 'md' }) {
  return (
    <button
      type="button"
      {...props}
      className={cx(
        'inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50',
        size === 'sm' ? 'h-7 px-2.5 text-[12px]' : 'h-8 px-3 text-[13px]',
        variant === 'primary' && 'bg-ink text-white hover:bg-[#33332E]',
        variant === 'secondary' && 'border border-[#E2DDD3] bg-white text-ink hover:bg-[#F7F5F0]',
        variant === 'ghost' && 'text-neutral-600 hover:bg-[#F4F1EB] hover:text-ink',
        variant === 'danger' && 'bg-[#B43A31] text-white hover:bg-[#9E3128]',
        className,
      )}
    />
  );
}

export const inputClass =
  'h-8 rounded-lg border border-[#E2DDD3] bg-white px-2.5 text-[13px] text-ink placeholder:text-neutral-400 focus:border-[#9A7B3F] focus:outline-none focus:ring-2 focus:ring-[#C4A265]/30';

export function Select({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <label className="inline-flex items-center">
      <span className="sr-only">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} className={cx(inputClass, 'pr-7')}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function useFocusTrap(open: boolean, onClose: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const node = ref.current;
    const focusables = () =>
      Array.from(
        node?.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),input,select,textarea,[tabindex]:not([tabindex="-1"])') ?? [],
      );
    (focusables()[0] ?? node)?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
      }
      if (e.key !== 'Tab') return;
      const items = focusables();
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      previous?.focus?.();
    };
  }, [open, onClose]);
  return ref;
}

export function Drawer({
  open,
  onClose,
  label,
  children,
}: {
  open: boolean;
  onClose: () => void;
  label: string;
  children: React.ReactNode;
}) {
  const ref = useFocusTrap(open, onClose);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <button type="button" aria-label="Close panel" onClick={onClose} className="absolute inset-0 bg-[#1A1A17]/20" />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
        className="relative flex h-full w-full max-w-[760px] flex-col border-l border-[#E8E4DC] bg-white shadow-pop focus:outline-none motion-safe:animate-pop-in"
      >
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="absolute right-4 top-4 z-10 flex h-8 w-8 items-center justify-center rounded-lg text-neutral-500 hover:bg-[#F4F1EB] hover:text-ink"
        >
          <X size={16} />
        </button>
        {children}
      </div>
    </div>
  );
}

export function ReasonDialog({
  open,
  title,
  description,
  confirmLabel,
  danger,
  pending,
  error,
  onCancel,
  onConfirm,
  children,
  canConfirm = true,
}: {
  open: boolean;
  title: string;
  description?: string;
  confirmLabel: string;
  danger?: boolean;
  pending?: boolean;
  error?: unknown;
  onCancel: () => void;
  onConfirm: (reason: string) => void;
  children?: React.ReactNode;
  canConfirm?: boolean;
}) {
  const [reason, setReason] = useState('');
  const ref = useFocusTrap(open, onCancel);
  const id = useId();
  useEffect(() => {
    if (open) setReason('');
  }, [open]);
  if (!open) return null;
  const valid = reason.trim().length >= 3 && canConfirm;
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4">
      <button type="button" aria-label="Cancel" onClick={onCancel} className="absolute inset-0 bg-[#1A1A17]/25" />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        className="relative w-full max-w-md rounded-[14px] border border-[#E8E4DC] bg-white p-5 shadow-pop motion-safe:animate-pop-in"
      >
        <h2 id={`${id}-title`} className="text-[15px] font-semibold text-ink">
          {title}
        </h2>
        {description && <p className="mt-1 text-[13px] text-neutral-500">{description}</p>}
        <form
          className="mt-4 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid && !pending) onConfirm(reason.trim());
          }}
        >
          {children}
          <label className="block">
            <span className="text-[12.5px] font-medium text-ink">Reason for the audit log</span>
            <textarea
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              rows={2}
              placeholder="For example: pilot extension agreed with the clinic owner"
              className={cx(inputClass, 'mt-1 h-auto w-full py-2')}
            />
          </label>
          {error ? <ErrorNote error={error} /> : null}
          <div className="flex justify-end gap-2 pt-1">
            <Button onClick={onCancel}>Cancel</Button>
            <Button type="submit" variant={danger ? 'danger' : 'primary'} disabled={!valid || pending}>
              {pending ? 'Saving…' : confirmLabel}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

export function Th({ children, className }: { children?: React.ReactNode; className?: string }) {
  return (
    <th scope="col" className={cx('whitespace-nowrap px-3 py-2 text-left text-[12px] font-medium text-neutral-500', className)}>
      {children}
    </th>
  );
}

export function Td({ children, className }: { children?: React.ReactNode; className?: string }) {
  return <td className={cx('whitespace-nowrap px-3 py-2.5 text-[13px] text-ink', className)}>{children}</td>;
}

export function KeyValue({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[12px] text-neutral-500">{label}</dt>
      <dd className="mt-0.5 truncate text-[13px] text-ink">{children}</dd>
    </div>
  );
}
