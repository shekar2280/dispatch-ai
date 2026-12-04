'use client';

import React, { useEffect } from 'react';
import Link from 'next/link';
import { AlertCircle, RotateCcw, Home } from 'lucide-react';

export default function ClinicError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="flex min-h-full flex-1 flex-col items-center justify-center p-6 font-sans text-ink">
      <div role="alert" className="ds-card w-full max-w-md space-y-5 p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-rose-50 text-rose-600 ring-1 ring-rose-200">
          <AlertCircle className="h-6 w-6" />
        </div>

        <div className="space-y-2">
          <h2 className="font-display text-xl font-semibold tracking-[-0.02em] text-ink">
            Workspace Error
          </h2>
          <p className="text-sm leading-relaxed text-neutral-600">
            An unexpected error occurred while loading this clinic workspace module.
          </p>
        </div>

        {error.message && (
          <div className="ds-inset max-h-24 overflow-y-auto break-all p-3 text-left font-mono text-xs text-neutral-700">
            {error.message}
          </div>
        )}

        <div className="flex items-center justify-center gap-3 pt-1">
          <button type="button" onClick={reset} className="ds-btn ds-btn-primary">
            <RotateCcw className="h-4 w-4" />
            <span>Try again</span>
          </button>
          <Link href="/clinic" className="ds-btn ds-btn-secondary">
            <Home className="h-4 w-4" />
            <span>Chamber</span>
          </Link>
        </div>
      </div>
    </div>
  );
}
