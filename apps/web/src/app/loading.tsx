import React from 'react';

export default function GlobalLoading() {
  return (
    <div className="flex min-h-dvh w-full flex-col items-center justify-center gap-5 bg-canvas px-6" role="status" aria-live="polite">
      <span className="relative flex h-12 w-12 items-center justify-center rounded-2xl bg-ink shadow-pop">
        <span className="ds-wave text-signal" data-live="true" aria-hidden="true">
          {[0.45, 0.9, 0.6, 1, 0.5].map((h, i) => (
            <i key={i} style={{ height: `${h * 70}%`, animationDelay: `${i * 110}ms` }} />
          ))}
        </span>
      </span>
      <div className="flex flex-col items-center gap-3">
        <span className="font-display text-base font-semibold tracking-[-0.01em] text-ink">Loading...</span>
        <span className="ds-skeleton h-1.5 w-40 rounded-full" aria-hidden="true" />
      </div>
    </div>
  );
}
