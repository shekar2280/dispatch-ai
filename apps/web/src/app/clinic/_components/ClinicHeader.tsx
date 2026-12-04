'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import {
  Menu,
  X,
  PhoneCall,
  LogOut,
  User,
  Settings,
  ChevronDown,
  CalendarDays,
  ShieldCheck,
} from 'lucide-react';
import { APP_CONFIG } from '@/lib/constants';
import Image from 'next/image';

interface ClinicHeaderProps {
  clinicName: string;
  specialty: string;
  doctorName: string;
  initials: string;
  pageTitle?: string;
  activeRole?: 'doctor' | 'receptionist';
  mobileMenuOpen: boolean;
  onToggleMobile: () => void;
  onOpenVoiceSimulator: () => void;
  onOpenBooking: () => void;
  onSignOut: () => void;
  isTrial?: boolean;
  isSuperAdmin?: boolean;
  trialRemainingMinutes?: number | null;
  voiceTotalMinutes?: number | null;
}

export function ClinicHeader({
  clinicName,
  specialty,
  doctorName,
  initials,
  pageTitle,
  activeRole = 'doctor',
  mobileMenuOpen,
  onToggleMobile,
  onOpenVoiceSimulator,
  onOpenBooking,
  onSignOut,
  isTrial = true,
  isSuperAdmin = false,
  trialRemainingMinutes,
  voiceTotalMinutes,
}: ClinicHeaderProps) {
  const trialChip = (() => {
    if (trialRemainingMinutes == null) {
      return { text: isTrial ? 'Trial' : 'Voice', compact: isTrial ? 'Trial' : 'Voice', wrap: 'border-neutral-300/60 bg-neutral-100 text-neutral-700', dot: 'bg-neutral-400' };
    }
    const mins = Math.max(0, Math.floor(trialRemainingMinutes));
    const total = voiceTotalMinutes != null ? Math.max(0, Math.floor(voiceTotalMinutes)) : null;
    const text = total != null && total > 0 ? `${mins} / ${total} min left` : `${mins} min left`;
    const compact = total != null && total > 0 ? `${mins}/${total}m` : `${mins}m`;
    if (mins > 30) return { text, compact, wrap: 'border-emerald-300/60 bg-emerald-50 text-emerald-800', dot: 'bg-emerald-500' };
    if (mins > 5) return { text, compact, wrap: 'border-amber-300/70 bg-amber-50 text-amber-800', dot: 'bg-amber-500' };
    return { text, compact, wrap: 'border-rose-300/70 bg-rose-50 text-rose-800', dot: 'bg-rose-500 animate-pulse' };
  })();
  const [isProfileOpen, setIsProfileOpen] = useState(false);

  const today = new Date().toLocaleDateString(undefined, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  });

  return (
    <header className="relative z-40 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-neutral-200/80 bg-white px-3 sm:px-5 lg:px-6">
      <div className="flex min-w-0 shrink items-center gap-2 sm:gap-3">
        <button
          onClick={onToggleMobile}
          className="ds-icon-btn -ml-1 lg:hidden"
          aria-label="Toggle navigation"
          aria-expanded={mobileMenuOpen}
        >
          {mobileMenuOpen ? <X className="h-[18px] w-[18px]" /> : <Menu className="h-[18px] w-[18px]" />}
        </button>

        <div className="flex min-w-0 items-center gap-2 sm:gap-2.5">
          <span
            className="max-w-[140px] truncate font-display text-[15px] font-semibold tracking-[-0.01em] text-ink sm:max-w-[260px] sm:text-base"
            title={clinicName}
          >
            {clinicName}
          </span>
          <span aria-hidden="true" className="h-3.5 w-px shrink-0 bg-neutral-200" />
          <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-neutral-200/80 bg-neutral-50/80 px-2.5 py-0.5 text-xs font-medium text-neutral-600 shadow-[0_1px_2px_rgba(0,0,0,0.02)]">
            <CalendarDays className="h-3 w-3 text-neutral-400" strokeWidth={1.75} />
            <span>{today}</span>
          </span>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
        <div
          className={`inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-xs font-semibold ${trialChip.wrap}`}
          title={trialChip.text}
          aria-label={trialChip.text}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${trialChip.dot}`} />
          <span className="sm:hidden">{trialChip.compact}</span>
          <span className="hidden sm:inline">{trialChip.text}</span>
        </div>

        {activeRole !== 'receptionist' && (
          <button
            type="button"
            onClick={onOpenVoiceSimulator}
            className="ds-btn ds-btn-secondary h-9 px-2.5 text-xs sm:px-3"
          >
            <span className="relative flex items-center justify-center">
              <PhoneCall className="h-4 w-4 text-signal-deep" strokeWidth={1.75} />
              <span className="absolute -right-0.5 -top-0.5 h-1.5 w-1.5 rounded-full bg-signal-deep ring-2 ring-white" />
            </span>
            <span className="hidden md:inline">Voice AI Simulator</span>
            <span className="sr-only sm:not-sr-only md:hidden">Test AI</span>
          </button>
        )}

        <div className="mx-0.5 hidden h-6 w-px bg-line sm:block" />

        <div className="relative">
          <button
            onClick={() => setIsProfileOpen(!isProfileOpen)}
            className={`flex h-10 cursor-pointer items-center gap-2 rounded-full pl-1 pr-1.5 transition-colors sm:pr-2.5 ${
              isSuperAdmin
                ? 'bg-gradient-to-r from-indigo-50/80 via-violet-50/70 to-indigo-50/80 ring-1 ring-inset ring-indigo-200/70 hover:from-indigo-100/80 hover:via-violet-100/70 hover:to-indigo-100/80'
                : 'hover:bg-neutral-100'
            }`}
            aria-label="Account menu"
            aria-haspopup="menu"
            aria-expanded={isProfileOpen}
          >
            <span className="relative inline-flex">
              <Image
                src={activeRole === 'receptionist' ? APP_CONFIG.receptionistProfileIcon : APP_CONFIG.profileIcon}
                alt={doctorName}
                width={32}
                height={32}
                className={`h-8 w-8 rounded-full bg-ink object-cover ring-2 ${
                  isSuperAdmin ? 'ring-indigo-500/80 shadow-[0_0_0_1px_rgba(255,255,255,0.9)]' : 'ring-white'
                }`}
              />
              {isSuperAdmin && (
                <span
                  aria-hidden="true"
                  className="absolute -bottom-0.5 -right-0.5 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-gradient-to-br from-indigo-500 to-violet-600 ring-2 ring-white"
                >
                  <ShieldCheck className="h-2 w-2 text-white" strokeWidth={3} />
                </span>
              )}
            </span>
            <div className="hidden max-w-[160px] text-left leading-tight md:block">
              <p className={`truncate text-[13px] font-semibold ${isSuperAdmin ? 'text-indigo-900' : 'text-ink'}`}>
                {doctorName}
              </p>
              <p className={`truncate text-xs ${isSuperAdmin ? 'text-indigo-600/90 font-medium' : 'text-neutral-500'}`}>
                {isSuperAdmin ? 'Platform Admin' : specialty}
              </p>
            </div>
            <ChevronDown
              className={`hidden h-4 w-4 transition-transform sm:block ${
                isSuperAdmin ? 'text-indigo-500' : 'text-neutral-400'
              } ${isProfileOpen ? 'rotate-180' : ''}`}
            />
          </button>

          {isProfileOpen && (
            <>
              <div className="fixed inset-0 z-40" onClick={() => setIsProfileOpen(false)} />
              <div className="ds-menu absolute right-0 z-50 mt-2 w-60 origin-top-right" role="menu">
                <div className="flex items-center gap-2.5 px-2.5 py-2">
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-neutral-100 text-xs font-semibold text-ink">{initials || <User className="h-4 w-4" />}</span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <p className="truncate text-[13px] font-semibold text-ink">{doctorName}</p>
                      {isSuperAdmin && (
                        <span className="shrink-0 rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-700 ring-1 ring-inset ring-indigo-200/80">
                          Admin
                        </span>
                      )}
                    </div>
                    <p className="truncate text-xs text-neutral-500">{clinicName}</p>
                  </div>
                </div>
                <div className="my-1 h-px bg-line" />
                {isSuperAdmin && (
                  <Link
                    href="/admin"
                    role="menuitem"
                    onClick={() => setIsProfileOpen(false)}
                    className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium text-indigo-700 transition-colors hover:bg-indigo-50"
                  >
                    <ShieldCheck className="h-4 w-4 text-indigo-600" strokeWidth={1.75} />
                    <span>Super-Admin Portal</span>
                  </Link>
                )}
                {activeRole !== 'receptionist' && (
                  <Link
                    href="/clinic/settings"
                    role="menuitem"
                    onClick={() => setIsProfileOpen(false)}
                    className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium text-ink transition-colors hover:bg-neutral-100"
                  >
                    <Settings className="h-4 w-4 text-neutral-500" strokeWidth={1.75} />
                    <span>Settings</span>
                  </Link>
                )}
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setIsProfileOpen(false);
                    onSignOut();
                  }}
                  className="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium text-rose-700 transition-colors hover:bg-rose-50"
                >
                  <LogOut className="h-4 w-4" strokeWidth={1.75} />
                  <span>Sign out</span>
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
