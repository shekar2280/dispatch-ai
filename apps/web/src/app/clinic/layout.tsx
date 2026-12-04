'use client';

import React, { useState, useEffect } from 'react';
import dynamic from 'next/dynamic';
import { usePathname, useRouter } from 'next/navigation';
import { useQueryClient } from '@tanstack/react-query';
import { CloudOff, Loader2 } from 'lucide-react';

import { ApiError, httpClient } from '@/lib/api/httpClient';
import { createClient } from '@/lib/supabase/client';

import { AppShellSkeleton } from './_components/ClinicSkeletons';
import { ClinicSidebar } from './_components/ClinicSidebar';
import { ClinicHeader } from './_components/ClinicHeader';
import { ClinicMobileBottomBar } from './_components/ClinicMobileBottomBar';
import { ToastHost } from './_components/toast';
import { useClinicBootstrap } from './_hooks/useClinicBootstrap';
import { useClinicRealTimeSync, useVoiceAllowanceQuery } from './_hooks/useClinicQueries';
import { mapClinicSettings } from './_hooks/useClinicQuery';
import { CLINIC_NAV_ITEMS } from './constants';
import { installClientErrorBuffer } from './_lib/clientErrors';
import { useClinicStore } from './store';

const QuickBookingModal = dynamic(
  () => import('./_components/QuickBookingModal').then((m) => m.QuickBookingModal),
  { ssr: false }
);

const ReceptionTransferDock = dynamic(
  () => import('./_components/ReceptionTransferDock').then((m) => m.ReceptionTransferDock),
  { ssr: false }
);

const VoiceSimulatorModal = dynamic(
  () => import('./_components/VoiceSimulatorModal').then((m) => m.VoiceSimulatorModal),
  { ssr: false }
);

const DOCTOR_ONLY_ROUTES = [
  '/clinic/patients',
  '/clinic/revenue',
  '/clinic/analytics',
  '/clinic/settings',
];

function isDoctorOnlyRoute(pathname: string | null): boolean {
  if (!pathname) return false;
  if (pathname === '/clinic') return true;
  return DOCTOR_ONLY_ROUTES.some((path) => pathname === path || pathname.startsWith(`${path}/`));
}

function getPageTitle(pathname: string | null): string {
  const match = [...CLINIC_NAV_ITEMS]
    .sort((a, b) => b.href.length - a.href.length)
    .find((item) => (item.href === '/clinic' ? pathname === '/clinic' : pathname?.startsWith(item.href)));
  return match?.label ?? '';
}

function getInitials(name: string): string {
  return name
    .replace(/^Dr\.\s*/, '')
    .split(' ')
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();
}

interface ClinicLayoutProps {
  children: React.ReactNode;
}

export default function ClinicLayout({ children }: ClinicLayoutProps) {
  const pathname = usePathname();
  const router = useRouter();
  useEffect(() => {
    installClientErrorBuffer();
  }, []);

  const queryClient = useQueryClient();
  const bootstrap = useClinicBootstrap();
  const [sessionReady, setSessionReady] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  const [doctorName, setDoctorName] = useState('Doctor');
  const [specialty, setSpecialty] = useState('General Practice');
  const [clinicName, setClinicName] = useState('Clinic Portal');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [voiceSimulatorOpen, setVoiceSimulatorOpen] = useState(false);
  const [sidebarHovered, setSidebarHovered] = useState(false);

  const setBookingModalOpen = useClinicStore((s) => s.setBookingModalOpen);
  const setBookingModalType = useClinicStore((s) => s.setBookingModalType);
  const setTenantSession = useClinicStore((s) => s.setTenantSession);
  const setActiveRole = useClinicStore((s) => s.setActiveRole);
  const activeRole = useClinicStore((s) => s.activeRole);
  const currentOrgId = useClinicStore((s) => s.orgId);
  useClinicRealTimeSync(sessionReady ? currentOrgId : null);
  const { data: voiceAllowance } = useVoiceAllowanceQuery(sessionReady && !signingOut ? currentOrgId : null);

  const doctorOnlyRoute = isDoctorOnlyRoute(pathname);
  const needsRoleRedirect = bootstrap.data?.role === 'receptionist' && doctorOnlyRoute;

  useEffect(() => {
    if (bootstrap.error instanceof ApiError && bootstrap.error.status === 401) router.replace('/login');
    if (bootstrap.error instanceof ApiError && bootstrap.error.status === 410) router.replace('/restore');
    if (bootstrap.error instanceof ApiError && bootstrap.error.data?.reason === 'platform_admin') {
      router.replace('/admin');
      return;
    }
    if (bootstrap.error instanceof ApiError && bootstrap.error.status === 403) {
      const reason = bootstrap.error.data?.reason === 'no_clinic' ? 'no_clinic' : 'access_revoked';
      void (async () => {
        try { await httpClient.post('/api/v1/auth/logout').catch(() => {}); } catch {}
        try { await createClient().auth.signOut(); } catch {}
        if (typeof window !== 'undefined') {
          localStorage.removeItem('clinic_org_id');
          sessionStorage.clear();
          window.location.href = `/login?error=${reason}`;
        }
      })();
      return;
    }
    const data = bootstrap.data;
    if (!data) return;
    const previous = useClinicStore.getState();
    if (previous.orgId !== data.membership.org_id || previous.doctorId !== data.user.id) {
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== 'clinic-bootstrap' });
      useClinicStore.setState({ ...useClinicStore.getInitialState() });
    }
    setActiveRole(data.role);
    if (data.membership.org_id) {
      setTenantSession(data.membership.org_id, data.user.id);
      localStorage.setItem('clinic_org_id', data.membership.org_id);
    }
    const settings = mapClinicSettings(data.membership, data.user.email);
    queryClient.setQueryData(['clinic-settings', data.membership.org_id, data.user.id], settings);
    queryClient.setQueryData(['clinic-organization', data.membership.org_id], data.organization);
    localStorage.removeItem('clinic_staff_session');
    setClinicName(settings.clinicName);
    setDoctorName(
      data.role === 'receptionist'
        ? data.membership.display_name || data.membership.full_name || 'Front Desk Staff'
        : settings.doctorName || data.membership.display_name || data.membership.full_name || 'Dr. Sarah Jenkins'
    );
    setSpecialty(data.role === 'receptionist' ? 'Reception & Triage' : settings.specialty);
    setSessionReady(true);
  }, [bootstrap.data, bootstrap.error, queryClient, router, setActiveRole, setTenantSession]);

  useEffect(() => {
    if (needsRoleRedirect) router.replace('/clinic/schedule');
  }, [needsRoleRedirect, router]);

  useEffect(() => {
    const { data: { subscription } } = createClient().auth.onAuthStateChange((event, session) => {
      if (event === 'SIGNED_OUT' || (event === 'SIGNED_IN' && bootstrap.data && session?.user.id !== bootstrap.data.user.id)) {
        setSessionReady(false);
        queryClient.clear();
        useClinicStore.setState({ ...useClinicStore.getInitialState() });
        localStorage.removeItem('clinic_org_id');
        window.location.href = '/login';
      }
    });
    return () => subscription.unsubscribe();
  }, [bootstrap.data, queryClient]);

  const handleSignOut = async () => {
    setSigningOut(true);
    await queryClient.cancelQueries();
    queryClient.clear();
    await new Promise((r) => setTimeout(r, 0));
    try {
      await httpClient.post('/api/v1/auth/logout').catch(() => {});
    } catch {
    }
    try {
      const supabase = createClient();
      await supabase.auth.signOut({ scope: 'local' });
    } catch {
    } finally {
      if (typeof window !== 'undefined') {
        const dismissed = localStorage.getItem('dispatch_onboarding_dismissed');
        const keysToKeep = Object.keys(localStorage).filter((k) => k.startsWith('dispatch_onboarding_'));
        const preserved: Record<string, string> = {};
        for (const k of keysToKeep) {
          const v = localStorage.getItem(k);
          if (v) preserved[k] = v;
        }

        localStorage.clear();
        sessionStorage.clear();
        document.cookie = 'clinic_staff_session=; path=/; max-age=0; SameSite=Lax';

        if (dismissed) localStorage.setItem('dispatch_onboarding_dismissed', dismissed);
        for (const [k, v] of Object.entries(preserved)) {
          localStorage.setItem(k, v);
        }

        window.location.href = '/login';
      }
    }
  };

  const pageTitle = getPageTitle(pathname);
  const initials = getInitials(doctorName);

  if (signingOut) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-canvas">
        <Loader2 className="h-5 w-5 animate-spin text-signal" />
      </div>
    );
  }

  if (bootstrap.isError) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-5 bg-canvas px-6 text-center">
        <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-ink text-white shadow-pop">
          <CloudOff className="h-5 w-5 text-rose-300" />
        </span>
        <p role="alert" className="font-display text-base font-semibold tracking-[-0.01em] text-ink">
          Something went wrong loading your workspace.
        </p>
        <div className="flex flex-wrap items-center justify-center gap-2">
          {bootstrap.error instanceof ApiError && bootstrap.error.status === 403 && (
            <button onClick={() => router.push('/signup')} className="ds-btn ds-btn-secondary">Complete clinic setup</button>
          )}
          <button onClick={() => void bootstrap.refetch()} className="ds-btn ds-btn-primary">Try again</button>
          <button onClick={() => void handleSignOut()} className="ds-btn ds-btn-ghost">Sign out</button>
        </div>
      </div>
    );
  }

  if (!sessionReady || needsRoleRedirect) {
    return <AppShellSkeleton />;
  }

  const subscriptionPlan = bootstrap.data?.subscription?.plan;
  const isSuperAdmin = Boolean(bootstrap.data?.isSuperAdmin);
  const isTrial = !subscriptionPlan || ['trial', 'free'].includes(subscriptionPlan);
  const trialRemainingMinutes = voiceAllowance
    ? Math.floor((voiceAllowance.remaining_seconds ?? 0) / 60)
    : null;
  const voiceTotalMinutes = voiceAllowance
    ? Math.floor((voiceAllowance.limit_seconds ?? 0) / 60)
    : null;

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-canvas font-sans text-ink">
      <ClinicSidebar
        mobileMenuOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
        pathname={pathname}
        isHovered={sidebarHovered}
        onHoverChange={setSidebarHovered}
      />

      <div className="flex h-dvh min-w-0 flex-1 flex-col overflow-hidden">
        <ClinicHeader
          clinicName={clinicName}
          specialty={specialty}
          doctorName={doctorName}
          initials={initials}
          pageTitle={pageTitle}
          activeRole={activeRole}
          mobileMenuOpen={mobileMenuOpen}
          onToggleMobile={() => setMobileMenuOpen(!mobileMenuOpen)}
          onOpenVoiceSimulator={() => setVoiceSimulatorOpen(true)}
          isTrial={isTrial}
          isSuperAdmin={isSuperAdmin}
          trialRemainingMinutes={trialRemainingMinutes}
          voiceTotalMinutes={voiceTotalMinutes}
          onOpenBooking={() => {
            setBookingModalType('Pre-booked');
            setBookingModalOpen(true);
          }}
          onSignOut={handleSignOut}
        />

        <main
          id="clinic-main"
          className={`flex flex-1 flex-col overflow-y-auto pb-24 lg:pb-0 ${pathname?.startsWith('/clinic/settings') ? '' : 'p-3 pb-28 sm:p-5 sm:pb-28 lg:p-6 lg:pb-6'}`}
        >
          <div className="mx-auto flex min-h-0 w-full max-w-[1600px] flex-1 flex-col">{children}</div>
        </main>
      </div>

      <ClinicMobileBottomBar />

      <QuickBookingModal />

      <ToastHost />

      {sessionReady && <ReceptionTransferDock orgId={currentOrgId} />}

      <VoiceSimulatorModal
        isOpen={voiceSimulatorOpen}
        onClose={() => setVoiceSimulatorOpen(false)}
        orgId={currentOrgId || undefined}
      />
    </div>
  );
}
