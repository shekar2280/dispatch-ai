'use client';

import Link from 'next/link';
import { ArrowUpRight, RefreshCw, Unplug } from 'lucide-react';

export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="relative isolate flex min-h-dvh items-center justify-center overflow-hidden bg-canvas px-6 py-12 text-ink">
      <div aria-hidden="true" className="ds-dot-bg absolute inset-0 -z-10 opacity-60" />
      <section aria-labelledby="error-title" role="alert" className="ds-dialog relative w-full max-w-lg p-7 text-center sm:p-12">
        <div className="flex items-center justify-between text-xs font-semibold">
          <span className="font-display tracking-[-0.01em]">Dispatch AI</span>
          <span className="rounded-full border border-rose-200 bg-rose-50 px-3 py-1 text-rose-800">Something went wrong</span>
        </div>
        <div aria-hidden="true" className="mx-auto my-10 flex h-16 w-16 items-center justify-center rounded-2xl bg-ink shadow-pop">
          <Unplug className="h-7 w-7 text-signal" strokeWidth={1.5} />
        </div>
        <h1 id="error-title" className="font-display text-3xl font-semibold leading-tight tracking-[-0.03em] sm:text-4xl">Let’s try that again.</h1>
        <p className="mx-auto mt-3 max-w-xs text-sm leading-relaxed text-neutral-600">Nothing was lost. Retry, or head back to today’s schedule.</p>
        <div className="mt-8 grid gap-3 sm:grid-cols-2">
          <button type="button" onClick={reset} className="ds-btn ds-btn-lg ds-btn-primary">
            <RefreshCw className="h-4 w-4" /> Try again
          </button>
          <Link href="/clinic/schedule" className="ds-btn ds-btn-lg ds-btn-secondary">
            Back to schedule <ArrowUpRight className="h-4 w-4" />
          </Link>
        </div>
      </section>
    </main>
  );
}
