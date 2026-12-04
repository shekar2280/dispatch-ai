import Link from 'next/link';
import { ArrowUpRight, MapPinOff } from 'lucide-react';

export default function NotFound() {
  return (
    <main className="relative isolate flex min-h-dvh items-center justify-center overflow-hidden bg-ink px-6 py-12 text-white">
      <div aria-hidden="true" className="ds-grid-bg absolute inset-0 -z-10" />
      <div aria-hidden="true" className="absolute left-1/2 top-[-200px] -z-10 h-[420px] w-[720px] -translate-x-1/2 rounded-full bg-signal/30 blur-[110px]" />
      <section aria-labelledby="not-found-title" className="ds-glass-dark relative w-full max-w-lg rounded-3xl p-7 text-center sm:p-12">
        <div className="flex items-center justify-between text-xs font-semibold">
          <span className="font-display tracking-[-0.01em]">Dispatch AI</span>
          <span className="rounded-full border border-white/10 bg-white/[0.06] px-3 py-1 font-mono text-neutral-300">404</span>
        </div>
        <div aria-hidden="true" className="mx-auto my-10 flex h-16 w-16 items-center justify-center rounded-2xl bg-white/[0.08] ring-1 ring-white/10">
          <MapPinOff className="h-7 w-7 text-signal" strokeWidth={1.5} />
        </div>
        <p className="ds-eyebrow text-neutral-400">Page not found</p>
        <h1 id="not-found-title" className="mt-3 font-display text-3xl font-semibold leading-tight tracking-[-0.03em] sm:text-4xl">This page has<br />gone missing.</h1>
        <p className="mx-auto mt-3 max-w-xs text-sm leading-relaxed text-neutral-300">The link may be out of date, or the page may have moved.</p>
        <Link href="/clinic/schedule" className="ds-btn ds-btn-lg mt-8 w-full bg-white text-ink hover:bg-neutral-100">
          Back to schedule <ArrowUpRight className="h-4 w-4" />
        </Link>
      </section>
    </main>
  );
}
