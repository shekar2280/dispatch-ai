'use client';

import React from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  LayoutDashboard,
  CalendarClock,
  Users,
  Receipt,
} from 'lucide-react';
import { useClinicStore } from '../store';

export function ClinicMobileBottomBar() {
  const pathname = usePathname();
  const activeRole = useClinicStore((s) => s.activeRole);

  const isNavActive = (href: string) =>
    href === '/clinic' ? pathname === '/clinic' : pathname.startsWith(href);

  const itemClass = (href: string) =>
    `flex min-h-12 min-w-[58px] flex-col items-center justify-center gap-0.5 rounded-xl px-2 text-[11px] transition-colors ${
      isNavActive(href) ? 'bg-neutral-100 font-semibold text-ink' : 'font-medium text-neutral-500 hover:text-ink'
    }`;
  const current = (href: string) => (isNavActive(href) ? ('page' as const) : undefined);

  return (
    <nav
      aria-label="Quick navigation"
      className="ds-glass safe-area-bottom fixed inset-x-3 bottom-3 z-40 flex items-center justify-around rounded-3xl px-2 pt-2 lg:hidden"
    >
      {activeRole === 'doctor' && (
        <Link href="/clinic" aria-current={current('/clinic')} className={itemClass('/clinic')}>
          <LayoutDashboard className="h-[18px] w-[18px]" />
          <span>Chamber</span>
        </Link>
      )}

      <Link href="/clinic/schedule" aria-current={current('/clinic/schedule')} className={itemClass('/clinic/schedule')}>
        <CalendarClock className="h-[18px] w-[18px]" />
        <span>Queue</span>
      </Link>

      <Link href="/clinic/patients" aria-current={current('/clinic/patients')} className={itemClass('/clinic/patients')}>
        <Users className="h-[18px] w-[18px]" />
        <span>Patients</span>
      </Link>

      {activeRole === 'doctor' && (
        <Link href="/clinic/revenue" aria-current={current('/clinic/revenue')} className={itemClass('/clinic/revenue')}>
          <Receipt className="h-[18px] w-[18px]" />
          <span>Billing</span>
        </Link>
      )}
    </nav>
  );
}
