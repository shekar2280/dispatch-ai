import { createServerClient } from '@supabase/ssr';
import { NextRequest, NextResponse } from 'next/server';

export async function GET(request: NextRequest) {
  const code = request.nextUrl.searchParams.get('code');
  const nextParam = request.nextUrl.searchParams.get('next');

  const loginUrl = request.nextUrl.clone();
  loginUrl.pathname = '/login';
  loginUrl.search = '';

  if (!code) {
    loginUrl.searchParams.set('error', 'confirmation_failed');
    return NextResponse.redirect(loginUrl);
  }

  let targetPath = '/clinic';
  if (nextParam === '/signup') {
    targetPath = '/signup';
  } else if (nextParam && nextParam.startsWith('/invite/') && !nextParam.startsWith('//')) {
    targetPath = nextParam;
  } else if (nextParam && nextParam.startsWith('/clinic') && !nextParam.startsWith('//')) {
    targetPath = nextParam;
  }

  const targetUrl = request.nextUrl.clone();
  targetUrl.pathname = targetPath;
  targetUrl.search = '';

  const response = NextResponse.redirect(targetUrl);

  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    (process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY || process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY)!,
    {
      cookies: {
        getAll() {
          return request.cookies.getAll();
        },
        setAll(cookiesToSet: Array<{ name: string; value: string; options?: any }>) {
          cookiesToSet.forEach(({ name, value, options }) => {
            response.cookies.set(name, value, options);
          });
        },
      },
    }
  );

  const { data: exchangeData, error: sessionError } = await supabase.auth.exchangeCodeForSession(code);
  if (sessionError) {
    loginUrl.searchParams.set('error', 'confirmation_failed');
    const failedResponse = NextResponse.redirect(loginUrl);
    response.cookies.getAll().forEach((cookie) => failedResponse.cookies.set(cookie));
    return failedResponse;
  }

  const token = exchangeData?.session?.access_token;
  if (token && targetPath !== '/signup' && !targetPath.startsWith('/invite/')) {
    const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8000';
    try {
      const res = await fetch(`${apiBase}/api/v1/auth/me`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.status === 410) {
        targetUrl.pathname = '/restore';
        const restoreResponse = NextResponse.redirect(targetUrl);
        response.cookies.getAll().forEach((cookie) => restoreResponse.cookies.set(cookie));
        return restoreResponse;
      }
      if (res.ok) {
        const payload = await res.json();
        if (!payload?.user?.org_id) {
          targetUrl.pathname = '/signup';
          const signupResponse = NextResponse.redirect(targetUrl);
          response.cookies.getAll().forEach((cookie) => signupResponse.cookies.set(cookie));
          return signupResponse;
        }
      }
    } catch {
    }
  }

  return response;
}
