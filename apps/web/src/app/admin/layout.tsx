'use client';

import React, { Suspense, useCallback, useEffect, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  Buildings,
  ChartLineUp,
  ClockCounterClockwise,
  CurrencyDollar,
  Heartbeat,
  List,
  MagnifyingGlass,
  PhoneCall,
  SignOut,
  SquaresFour,
  Tray,
  ArrowSquareOut,
  X,
} from '@phosphor-icons/react';
import { APP_CONFIG } from '@/lib/constants';
import { createClient } from '@/lib/supabase/client';
import { CallInspector } from './_components/CallInspector';
import { CommandPalette } from './_components/CommandPalette';
import { Dot, cx } from './_components/ui';
import { useInboxUnread, useSystemHealth } from './_hooks/useAdminQueries';
import { fmtDuration } from './_lib/format';

type NavItem = { label: string; href: string; icon: typeof SquaresFour };

const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: 'Operate',
    items: [
      { label: 'Command center', href: '/admin', icon: SquaresFour },
      { label: 'Calls', href: '/admin/calls', icon: PhoneCall },
      { label: 'Clinics', href: '/admin/clinics', icon: Buildings },
    ],
  },
  {
    group: 'Analyse',
    items: [
      { label: 'Voice quality', href: '/admin/voice-quality', icon: ChartLineUp },
      { label: 'Costs and limits', href: '/admin/costs', icon: CurrencyDollar },
    ],
  },
  {
    group: 'Platform',
    items: [
      { label: 'System health', href: '/admin/health', icon: Heartbeat },
      { label: 'Inbox', href: '/admin/inbox', icon: Tray },
      { label: 'Audit and data', href: '/admin/audit', icon: ClockCounterClockwise },
    ],
  },
];

const PAGES = NAV.flatMap((g) => g.items.map((i) => ({ label: i.label, href: i.href })));

const STATUS_TEXT = { ok: 'All systems normal', degraded: 'Degraded', down: 'Outage' } as const;
const STATUS_TONE = { ok: 'good', degraded: 'warn', down: 'bad' } as const;

function isActive(pathname: string, href: string) {
  return href === '/admin' ? pathname === '/admin' : pathname === href || pathname.startsWith(`${href}/`);
}

function Sidebar({ pathname, onNavigate }: { pathname: string; onNavigate?: () => void }) {
  const { data: unread } = useInboxUnread();
  const signOut = async () => {
    await createClient().auth.signOut({ scope: 'local' });
    window.location.href = '/login';
  };
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 shrink-0 items-center gap-2.5 px-5">
        <Image src={APP_CONFIG.logoPath} alt="" width={32} height={32} className="h-8 w-8 shrink-0 object-contain" />
        <div className="leading-tight">
          <p className="font-display text-[15px] font-semibold tracking-[-0.02em] text-ink">Dispatch</p>
          <p className="text-[11.5px] text-neutral-500">Platform admin</p>
        </div>
      </div>
      <nav aria-label="Admin" className="flex-1 space-y-5 overflow-y-auto px-3 pb-4 pt-3">
        {NAV.map((group) => (
          <div key={group.group}>
            <p className="px-2.5 pb-1.5 text-[11.5px] font-medium text-neutral-400">{group.group}</p>
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const active = isActive(pathname, item.href);
                const Icon = item.icon;
                const badge = item.href === '/admin/inbox' && unread?.count ? unread.count : null;
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      onClick={onNavigate}
                      aria-current={active ? 'page' : undefined}
                      className={cx(
                        'relative flex items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-[13.5px] transition-colors',
                        active ? 'bg-[#F4F1EB] font-medium text-ink' : 'text-neutral-600 hover:bg-[#F8F6F2] hover:text-ink',
                      )}
                    >
                      {active && <span aria-hidden="true" className="absolute -left-3 top-1.5 bottom-1.5 w-[3px] rounded-r bg-[#C4A265]" />}
                      <Icon size={16} weight={active ? 'fill' : 'regular'} className={active ? 'text-ink' : 'text-neutral-500'} />
                      <span className="flex-1">{item.label}</span>
                      {badge ? (
                        <span className="rounded-full bg-ink px-1.5 text-[11px] font-medium tabular-nums text-white">
                          {badge}
                          <span className="sr-only"> new</span>
                        </span>
                      ) : null}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      <div className="space-y-0.5 border-t border-[#EFECE6] p-3">
        <Link
          href="/clinic"
          className="flex items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-[13px] text-neutral-600 hover:bg-[#F8F6F2] hover:text-ink"
        >
          <ArrowSquareOut size={15} />
          Open clinic workspace
        </Link>
        <button
          type="button"
          onClick={signOut}
          className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-[13px] text-neutral-600 hover:bg-[#F8F6F2] hover:text-ink"
        >
          <SignOut size={15} />
          Sign out
        </button>
      </div>
    </div>
  );
}

function CapRing({ value }: { value: number }) {
  const r = 6;
  const c = 2 * Math.PI * r;
  const v = Math.min(100, Math.max(0, value));
  const color = v >= 100 ? '#C8433A' : v >= 80 ? '#B98A2C' : '#1A1A17';
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" role="img" aria-label={`${v}% of the platform daily voice limit used`} className="-rotate-90">
      <circle cx="8" cy="8" r={r} fill="none" stroke="#EEEBE4" strokeWidth="2.5" />
      {v > 0 && (
        <circle cx="8" cy="8" r={r} fill="none" stroke={color} strokeWidth="2.5" strokeLinecap="round" strokeDasharray={`${Math.max((v / 100) * c, 1.5)} ${c}`} />
      )}
    </svg>
  );
}

function StatusLine({ onSearch, onMenu }: { onSearch: () => void; onMenu: () => void }) {
  const { data: health } = useSystemHealth();
  const cap = health?.capacity;
  const capPct = cap && cap.daily_seconds_cap ? Math.round((cap.seconds_today / cap.daily_seconds_cap) * 100) : null;
  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-[#EFECE6] bg-white/90 px-4 backdrop-blur lg:px-8">
      <button
        type="button"
        onClick={onMenu}
        aria-label="Open navigation"
        className="flex h-8 w-8 items-center justify-center rounded-lg text-neutral-600 hover:bg-[#F4F1EB] lg:hidden"
      >
        <List size={18} />
      </button>
      <button
        type="button"
        onClick={onSearch}
        className="flex h-8 min-w-0 flex-1 items-center gap-2 rounded-lg border border-[#E8E4DC] bg-[#FAF9F6] px-3 text-left text-[13px] text-neutral-500 hover:border-[#D9D3C8] sm:max-w-[360px]"
      >
        <MagnifyingGlass size={14} aria-hidden="true" />
        <span className="flex-1 truncate">Find a clinic, person, phone or call</span>
        <kbd className="hidden rounded border border-[#E2DDD3] bg-white px-1.5 font-sans text-[11px] text-neutral-500 sm:inline">Ctrl K</kbd>
      </button>
      <Link
        href="/admin/health"
        title={health?.reasons.join('\n') || 'Open system health'}
        className="ml-auto flex h-8 shrink-0 items-center divide-x divide-[#EFECE6] whitespace-nowrap rounded-full border border-[#E8E4DC] bg-white text-[12.5px] leading-none text-neutral-600 hover:border-[#D9D3C8]"
      >
        {cap && (
          <span className="hidden items-center gap-1.5 px-3 md:inline-flex" title="Calls on the line right now">
            <Dot tone={cap.live_calls ? 'info' : 'muted'} pulse={cap.live_calls > 0} />
            <span className="font-medium tabular-nums text-ink">{cap.live_calls}</span>
            live
          </span>
        )}
        {cap && (
          <span
            className="hidden items-center gap-2 px-3 xl:inline-flex"
            title="Voice time used today by all clinics together (UTC). New calls are refused at the platform daily limit."
          >
            <CapRing value={capPct ?? 0} />
            <span>
              <span className="font-medium tabular-nums text-ink">{fmtDuration(cap.seconds_today)}</span>
              <span className="text-neutral-500"> / {fmtDuration(cap.daily_seconds_cap)} voice today</span>
            </span>
          </span>
        )}
        <span className="inline-flex items-center gap-1.5 px-3 text-ink">
          <Dot tone={health ? STATUS_TONE[health.status] : 'muted'} pulse={health?.status === 'down'} />
          {health ? (
            <>
              {STATUS_TEXT[health.status]}
              {health.status !== 'ok' && health.reasons.length ? (
                <span className="text-neutral-500">
                  {' '}
                  ({health.reasons.length})
                </span>
              ) : null}
            </>
          ) : (
            <span className="text-neutral-500">Checking</span>
          )}
        </span>
      </Link>
    </header>
  );
}

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const closePalette = useCallback(() => setPaletteOpen(false), []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => setMenuOpen(false), [pathname]);

  return (
    <div className="min-h-screen bg-white text-ink">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[232px] border-r border-[#EFECE6] bg-white lg:block">
        <Sidebar pathname={pathname} />
      </aside>
      {menuOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button type="button" aria-label="Close navigation" className="absolute inset-0 bg-[#1A1A17]/25" onClick={() => setMenuOpen(false)} />
          <div className="relative h-full w-[260px] bg-white shadow-pop">
            <button
              type="button"
              onClick={() => setMenuOpen(false)}
              aria-label="Close navigation"
              className="absolute right-3 top-3 flex h-8 w-8 items-center justify-center rounded-lg text-neutral-500 hover:bg-[#F4F1EB]"
            >
              <X size={16} />
            </button>
            <Sidebar pathname={pathname} onNavigate={() => setMenuOpen(false)} />
          </div>
        </div>
      )}
      <div className="lg:pl-[232px]">
        <StatusLine onSearch={() => setPaletteOpen(true)} onMenu={() => setMenuOpen(true)} />
        <main className="mx-auto max-w-[1440px] px-4 py-7 lg:px-8">
          <Suspense fallback={null}>{children}</Suspense>
        </main>
      </div>
      <CommandPalette open={paletteOpen} onClose={closePalette} pages={PAGES} />
      <Suspense fallback={null}>
        <CallInspector />
      </Suspense>
    </div>
  );
}
