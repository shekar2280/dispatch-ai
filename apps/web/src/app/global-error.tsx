'use client';

import React from 'react';

/* Renders outside the root layout, so it cannot rely on app fonts or the
   stylesheet being loaded: colours are inlined as a fallback. */
export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body
        className="flex min-h-screen items-center justify-center bg-canvas p-6 font-sans text-ink"
        style={{ background: '#F3F5F9', color: '#0B1220', fontFamily: 'ui-sans-serif, system-ui, sans-serif' }}
      >
        <div role="alert" className="ds-dialog w-full max-w-md space-y-4 p-8 text-center" style={{ background: '#FFFFFF' }}>
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-ink text-lg font-semibold text-white" style={{ background: '#0B1220', color: '#FFFFFF' }}>
            !
          </div>
          <h2 className="font-display text-xl font-semibold tracking-[-0.02em] text-ink">Application Error</h2>
          <p className="text-sm leading-relaxed text-neutral-600">
            A critical error occurred while initializing the application.
          </p>
          <button type="button" onClick={reset} className="ds-btn ds-btn-primary">
            Reload Application
          </button>
        </div>
      </body>
    </html>
  );
}
