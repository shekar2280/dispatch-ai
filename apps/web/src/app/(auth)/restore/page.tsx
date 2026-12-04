'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { createClient } from '@/lib/supabase/client';
import { httpClient, ApiError } from '@/lib/api/httpClient';
import { AlertTriangle, CheckCircle2, Loader2, RotateCcw } from 'lucide-react';

type Phase = 'checking' | 'can_restore' | 'restoring' | 'restored' | 'gone' | 'error';

export default function RestoreAccountPage() {
  const [phase, setPhase] = useState<Phase>('checking');
  const [purgeAt, setPurgeAt] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState('');

  const check = useCallback(async () => {
    try {
      await httpClient.get('/api/v1/auth/me');
      // 200 means not deleted — go straight to the app.
      window.location.href = '/clinic';
    } catch (err) {
      if (err instanceof ApiError && err.status === 410) {
        const detail: any = (err as any).data?.detail || {};
        if (detail?.can_restore && detail?.scheduled_purge_at) {
          setPurgeAt(detail.scheduled_purge_at);
          setPhase('can_restore');
          return;
        }
        setPhase('gone');
        return;
      }
      if (err instanceof ApiError && err.status === 401) {
        window.location.href = '/login';
        return;
      }
      setErrorMsg(err instanceof Error ? err.message : 'Something went wrong.');
      setPhase('error');
    }
  }, []);

  useEffect(() => { void check(); }, [check]);

  const restore = async () => {
    setPhase('restoring');
    try {
      await httpClient.post('/api/v1/auth/restore-account');
      setPhase('restored');
      setTimeout(() => { window.location.href = '/clinic'; }, 1200);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Could not restore.');
      setPhase('error');
    }
  };

  const signOut = async () => {
    try {
      await createClient().auth.signOut({ scope: 'local' });
    } catch {}
    window.location.href = '/login';
  };

  const formattedDate = purgeAt
    ? new Date(purgeAt).toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' })
    : '';

  return (
    <div className="flex min-h-dvh items-center justify-center bg-canvas px-6">
      <div className="w-full max-w-md rounded-2xl border border-neutral-200 bg-white p-6 shadow-pop space-y-4">
        {phase === 'checking' && (
          <div className="flex flex-col items-center gap-3 py-8">
            <Loader2 className="h-5 w-5 animate-spin text-signal" />
            <p className="text-sm text-neutral-600">Checking your account…</p>
          </div>
        )}

        {phase === 'can_restore' && (
          <>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-amber-200 bg-amber-50 text-amber-600">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <div className="space-y-1">
              <h1 className="font-display text-lg font-semibold text-ink">Your clinic is scheduled for deletion</h1>
              <p className="text-sm text-neutral-600">
                Everything will be permanently deleted on <span className="font-semibold text-neutral-900">{formattedDate}</span>. Restore now to keep your patients, appointments, and transcripts.
              </p>
              <p className="text-xs text-neutral-500">Audio recordings were already deleted when you scheduled the deletion.</p>
            </div>
            <div className="flex items-center justify-end gap-2 pt-2 border-t border-neutral-100">
              <button
                type="button"
                onClick={signOut}
                className="px-3.5 py-1.5 rounded-lg text-xs font-medium text-neutral-600 hover:bg-neutral-100 transition-colors cursor-pointer"
              >
                Sign out
              </button>
              <button
                type="button"
                onClick={restore}
                className="flex items-center gap-1.5 bg-signal text-white hover:brightness-110 shadow-xs px-3.5 py-1.5 rounded-lg text-xs font-semibold cursor-pointer active:scale-[0.98] transition-all"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Restore clinic</span>
              </button>
            </div>
          </>
        )}

        {phase === 'restoring' && (
          <div className="flex flex-col items-center gap-3 py-8">
            <Loader2 className="h-5 w-5 animate-spin text-signal" />
            <p className="text-sm text-neutral-600">Restoring your clinic…</p>
          </div>
        )}

        {phase === 'restored' && (
          <div className="flex flex-col items-center gap-3 py-8 text-center">
            <CheckCircle2 className="h-6 w-6 text-emerald-600" />
            <p className="text-sm font-semibold text-neutral-900">Clinic restored.</p>
            <p className="text-xs text-neutral-500">Taking you back in…</p>
          </div>
        )}

        {phase === 'gone' && (
          <>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-neutral-200 bg-neutral-50 text-neutral-500">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <div className="space-y-1">
              <h1 className="font-display text-lg font-semibold text-ink">This account has been deleted</h1>
              <p className="text-sm text-neutral-600">
                The grace period has ended and the clinic was permanently removed. You can create a fresh clinic with this email.
              </p>
            </div>
            <div className="flex items-center justify-end gap-2 pt-2 border-t border-neutral-100">
              <Link href="/signup" className="flex items-center gap-1.5 bg-signal text-white hover:brightness-110 shadow-xs px-3.5 py-1.5 rounded-lg text-xs font-semibold cursor-pointer active:scale-[0.98] transition-all">
                Create a new clinic
              </Link>
            </div>
          </>
        )}

        {phase === 'error' && (
          <div className="space-y-3">
            <p className="text-sm text-rose-700">{errorMsg}</p>
            <button
              type="button"
              onClick={() => void check()}
              className="ds-btn ds-btn-secondary"
            >
              Try again
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
