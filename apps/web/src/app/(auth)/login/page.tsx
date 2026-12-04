'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { createClient } from '@/lib/supabase/client';
import { Loader2, Eye, EyeOff, ShieldAlert, ArrowRight } from 'lucide-react';

const inputCls = 'ds-input h-12 border-forest-900/15 focus:border-forest-600 focus:ring-forest-600/15';
const labelCls = 'ds-label';

export default function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const getDestination = useCallback(() => {
    if (typeof window === 'undefined') return '/clinic';
    const params = new URLSearchParams(window.location.search);
    const from = params.get('redirectedFrom');
    if (from && (from.startsWith('/clinic') || from.startsWith('/admin')) && !from.startsWith('//')) {
      return from;
    }
    return '/clinic';
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('error') === 'confirmation_failed') {
      setError('The sign-in link is invalid or expired. Please try again.');
    } else if (params.get('error') === 'access_revoked') {
      setError('Your clinic access has been revoked by the clinic administrator.');
    } else if (params.get('error') === 'no_clinic') {
      setError('No clinic is associated with this account. Please contact your clinic administrator or sign up to create one.');
    }
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const { data, error: authError } = await createClient().auth.signInWithPassword({
        email: email.trim(),
        password,
      });
      if (authError || !data?.session) {
        setError(authError?.message || 'Invalid email or password.');
        return;
      }
      window.location.assign(getDestination());
    } catch {
      setError('Sign in is temporarily unavailable. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const handleGoogleLogin = async () => {
    setGoogleLoading(true);
    setError(null);
    try {
      const dest = getDestination();
      const redirectUri = dest !== '/clinic'
        ? `${window.location.origin}/auth/callback?next=${encodeURIComponent(dest)}`
        : `${window.location.origin}/auth/callback`;
      const { error: authError } = await createClient().auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: redirectUri },
      });
      if (authError) setError(authError.message);
    } catch {
      setError('Google sign in is temporarily unavailable. Please try again.');
    } finally {
      setGoogleLoading(false);
    }
  };

  return (
    <>
      <div className="mb-8">
        <h1 className="font-display text-[34px] font-semibold leading-[1.05] tracking-[-0.04em] text-forest-950">
          Welcome <span className="font-serif text-[1.1em] font-normal italic tracking-[-0.01em] text-forest-600">back.</span>
        </h1>
        <p className="mt-2.5 text-[15px] text-neutral-500">
          Sign in to your clinic dashboard.
        </p>
      </div>

      {error && (
        <div role="alert" className="ds-banner ds-banner-error mb-5">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          <span>{error}</span>
        </div>
      )}

      <button
        type="button"
        onClick={handleGoogleLogin}
        disabled={googleLoading || loading}
        aria-busy={googleLoading}
        className="ds-btn h-12 w-full gap-3 rounded-xl border border-forest-900/15 bg-white text-forest-950 shadow-xs hover:border-forest-900/25 hover:bg-[#FBF9F4]"
      >
        {googleLoading ? (
          <Loader2 className="h-4 w-4 animate-spin text-ink" />
        ) : (
          <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
            <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
            <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
            <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
            <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
          </svg>
        )}
        <span className="text-sm font-semibold">Continue with Google</span>
      </button>

      <div className="my-6 flex items-center gap-3" role="separator">
        <span className="h-px flex-1 bg-forest-900/10" />
        <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-neutral-400">or with email</span>
        <span className="h-px flex-1 bg-forest-900/10" />
      </div>

      <form onSubmit={handleLogin} className="space-y-5" aria-busy={loading}>
        <div>
          <label htmlFor="login-email" className={labelCls}>Email address</label>
          <input
            id="login-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="doctor@yourclinic.com"
            aria-invalid={error ? true : undefined}
            className={inputCls}
          />
        </div>

        <div>
          <label htmlFor="login-password" className={labelCls}>Password</label>
          <div className="relative">
            <input
              id="login-password"
              type={showPassword ? 'text' : 'password'}
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              aria-invalid={error ? true : undefined}
              className={`${inputCls} pr-11`}
            />
            <button
              type="button"
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              onClick={() => setShowPassword((v) => !v)}
              className="absolute right-1.5 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-lg text-neutral-400 transition hover:bg-neutral-100 hover:text-ink"
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
        </div>

        <button
          type="submit"
          disabled={loading || googleLoading}
          className="ds-btn mk-btn-primary group h-12 w-full rounded-xl text-sm"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <>
              Sign in <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
            </>
          )}
        </button>
      </form>

      <p className="mt-8 text-center text-sm text-neutral-500">
        New clinic on Dispatch?{' '}
        <Link href="/signup" className="font-semibold text-forest-700 underline decoration-forest-300 underline-offset-4 transition hover:text-forest-950 hover:decoration-forest-700">
          Sign up
        </Link>
      </p>
    </>
  );
}
