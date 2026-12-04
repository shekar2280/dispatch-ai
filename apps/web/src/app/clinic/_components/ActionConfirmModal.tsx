'use client';

import React from 'react';
import {
  X,
  AlertTriangle,
  CheckCircle2,
  AlertCircle,
  Loader2,
} from 'lucide-react';

interface ActionConfirmModalProps {
  isOpen: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  cancelLabel?: string;
  variant?: 'emerald' | 'rose' | 'amber' | 'neutral';
  isSubmitting?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

export function ActionConfirmModal({
  isOpen,
  title,
  description,
  confirmLabel,
  cancelLabel = 'Cancel',
  variant = 'neutral',
  isSubmitting = false,
  onConfirm,
  onClose,
}: ActionConfirmModalProps) {
  if (!isOpen) return null;

  const variantStyles = {
    emerald: {
      icon: <CheckCircle2 className="w-5 h-5 text-emerald-700" />,
      iconBg: 'bg-emerald-50 ring-emerald-200',
      confirmBtn: 'ds-btn-primary',
    },
    rose: {
      icon: <AlertCircle className="w-5 h-5 text-rose-600" />,
      iconBg: 'bg-rose-50 ring-rose-200',
      confirmBtn: 'ds-btn-danger',
    },
    amber: {
      icon: <AlertTriangle className="w-5 h-5 text-amber-600" />,
      iconBg: 'bg-amber-50 ring-amber-200',
      confirmBtn: 'bg-amber-400 hover:bg-amber-300 text-ink',
    },
    neutral: {
      icon: <CheckCircle2 className="w-5 h-5 text-brand-600" />,
      iconBg: 'bg-brand-50 ring-brand-200',
      confirmBtn: 'ds-btn-primary',
    },
  }[variant];

  return (
    <div
      className="ds-overlay z-[80] flex items-end justify-center p-3 sm:items-center sm:p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget && !isSubmitting) onClose();
      }}
    >
      <div role="alertdialog" aria-modal="true" aria-labelledby="action-confirm-title" aria-describedby="action-confirm-desc" className="ds-dialog w-full max-w-md animate-pop-in overflow-hidden">
        <div className="flex items-start gap-4 p-5 sm:p-6">
          <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ring-1 ${variantStyles.iconBg}`}>
            {variantStyles.icon}
          </div>
          <div className="min-w-0 flex-1 pt-0.5">
            <h3 id="action-confirm-title" className="font-display text-base font-semibold leading-tight tracking-[-0.01em] text-ink">
              {title}
            </h3>
            <p id="action-confirm-desc" className="mt-2 text-sm leading-relaxed text-neutral-600">
              {description}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label="Close"
            className="ds-icon-btn -mr-1.5 -mt-1.5 h-8 w-8 shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex flex-col-reverse gap-2 border-t border-line bg-neutral-50 px-5 py-3.5 sm:flex-row sm:items-center sm:justify-end sm:px-6">
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            className="ds-btn ds-btn-secondary"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isSubmitting}
            className={`ds-btn ${variantStyles.confirmBtn}`}
          >
            {isSubmitting ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : null}
            <span>{confirmLabel}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
