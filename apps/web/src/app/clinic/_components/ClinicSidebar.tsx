"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { httpClient } from "@/lib/api/httpClient";
import { APP_CONFIG } from "@/lib/constants";
import { CLINIC_NAV_ITEMS } from "../constants";
import { useClinicStore } from "../store";
import { CheckCheck, LifeBuoy, type LucideIcon } from "lucide-react";
import { FeedbackModal } from "./FeedbackModal";
import {
  SquaresFour,
  CalendarDots,
  Phone,
  Users,
  Tray,
  Receipt,
  ChartBar,
  GearSix,
} from "@phosphor-icons/react";
import { createClient } from "@/lib/supabase/client";
import Image from "next/image";

interface ClinicSidebarProps {
  mobileMenuOpen: boolean;
  onCloseMobile: () => void;
  pathname: string;
  isHovered?: boolean;
  onHoverChange?: (hovered: boolean) => void;
}

function resolvePhosphorIcon(
  href: string,
): React.ComponentType<{
  size?: number;
  weight?: "thin" | "light" | "regular" | "bold" | "fill" | "duotone";
  className?: string;
}> {
  const h = href.toLowerCase();
  if (h.includes("schedule") || h.includes("queue")) return CalendarDots;
  if (h.includes("call") || h.includes("voice")) return Phone;
  if (h.includes("patient")) return Users;
  if (h.includes("action")) return Tray;
  if (h.includes("revenue") || h.includes("billing")) return Receipt;
  if (h.includes("analytic") || h.includes("report")) return ChartBar;
  if (h.includes("setting")) return GearSix;
  if (h === "/clinic") return SquaresFour;
  return SquaresFour;
}

export function ClinicSidebar({
  mobileMenuOpen,
  onCloseMobile,
  pathname,
  isHovered = false,
  onHoverChange,
}: ClinicSidebarProps) {
  const router = useRouter();
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const activeRole = useClinicStore((s) => s.activeRole);
  const hoverTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const currentOrgId = useClinicStore((s) => s.orgId);
  const missedCallsCount = useClinicStore((s) => s.missedCallsCount);
  const setMissedCallsCount = useClinicStore((s) => s.setMissedCallsCount);
  const lastViewedCallsTimestamp = useClinicStore((s) =>
    currentOrgId ? (s.viewedCallsByOrg[currentOrgId] ?? null) : null,
  );
  const markCallsAsViewed = useClinicStore((s) => s.markCallsAsViewed);

  useEffect(() => {
    if (missedCallsCount > 0) {
      document.title = `(${missedCallsCount}) Dispatch AI`;
    } else {
      document.title = "Dispatch AI";
    }
  }, [missedCallsCount]);

  const queryClient = useQueryClient();
  const { data: missedCallsData } = useQuery({
    queryKey: ["clinic", "missed-calls", currentOrgId],
    queryFn: ({ signal }) =>
      httpClient.get<{ calls?: Array<{ started_at?: string | null }> }>(
        "/api/v1/calls/calls?category=missed&limit=50",
        { orgId: currentOrgId, signal },
      ),
    enabled: Boolean(currentOrgId),
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });

  useEffect(() => {
    if (!currentOrgId) return;
    const calls = missedCallsData?.calls ?? [];
    const viewedAt = lastViewedCallsTimestamp ?? 0;
    const unseen = calls.filter((c) => {
      if (!c.started_at) return true;
      const ts = Date.parse(c.started_at);
      return Number.isNaN(ts) ? true : ts > viewedAt;
    }).length;
    setMissedCallsCount(unseen);
  }, [
    currentOrgId,
    missedCallsData,
    lastViewedCallsTimestamp,
    setMissedCallsCount,
  ]);

  useEffect(() => {
    if (!currentOrgId) return;
    const supabase = createClient();

    const channel = supabase
      .channel(`sidebar-calls-${currentOrgId}`)
      .on(
        "postgres_changes",
        {
          event: "*",
          schema: "public",
          table: "calls",
          filter: `org_id=eq.${currentOrgId}`,
        },
        (payload) => {
          if (!["INSERT", "UPDATE"].includes(payload.eventType)) return;
          void queryClient.invalidateQueries(
            { queryKey: ["clinic", "missed-calls", currentOrgId] },
            { cancelRefetch: false },
          );
        },
      )
      .subscribe();

    return () => {
      supabase.removeChannel(channel);
    };
  }, [currentOrgId, queryClient]);

  const isNavActive = (href: string) =>
    href === "/clinic" ? pathname === "/clinic" : pathname.startsWith(href);

  const visibleNavItems = CLINIC_NAV_ITEMS.filter((item) =>
    item.roles ? item.roles.includes(activeRole) : true,
  );

  const expanded = isHovered || mobileMenuOpen;

  const handleMouseEnter = () => {
    if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
    hoverTimerRef.current = setTimeout(() => onHoverChange?.(true), 120);
  };

  const handleMouseLeave = () => {
    if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
    onHoverChange?.(false);
  };

  useEffect(() => {
    return () => {
      if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
    };
  }, []);

  const navLinkClass = (active: boolean) =>
    `group relative flex h-11 w-full items-center gap-3 rounded-lg px-[14px] text-[13.5px] transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ink/20 ${
      active
        ? "bg-neutral-100 font-semibold text-ink"
        : "font-medium text-neutral-500 hover:bg-neutral-50 hover:text-ink"
    }`;

  const labelClass = `truncate whitespace-nowrap transition-opacity duration-150 ${
    expanded ? "opacity-100 delay-75" : "opacity-0"
  }`;

  return (
    <>
      <div aria-hidden="true" className="hidden w-[72px] shrink-0 lg:block" />

      <aside
        aria-label="Clinic navigation"
        onMouseEnter={handleMouseEnter}
        onMouseLeave={handleMouseLeave}
        className={`
          fixed inset-y-0 left-0 z-50 flex h-dvh flex-col overflow-hidden
          border-r border-neutral-200/80 bg-white select-none
          transition-[width,transform,box-shadow] duration-200 ease-[cubic-bezier(0.25,0.1,0.25,1)]
          lg:translate-x-0
          ${mobileMenuOpen ? "translate-x-0 shadow-pop" : "-translate-x-full"}
          ${expanded ? "w-[248px]" : "w-[72px]"}
          ${isHovered && !mobileMenuOpen ? "shadow-[8px_0_32px_rgba(0,0,0,0.08)]" : ""}
        `}
      >
        <div className="flex h-16 shrink-0 items-center border-b border-neutral-200/80 px-5">
          <Link
            href={activeRole === "doctor" ? "/clinic" : "/clinic/schedule"}
            className="flex min-w-0 items-center gap-2.5 rounded-lg"
            onClick={onCloseMobile}
            title="Dispatch AI"
          >
            <Image
              src={APP_CONFIG.logoPath}
              alt="Dispatch AI"
              width={32}
              height={32}
              className="h-8 w-8 shrink-0 object-contain"
            />
            <span className={`flex min-w-0 items-center gap-1.5 ${labelClass}`}>
              <span className="font-display text-[15px] font-semibold leading-none tracking-[-0.02em] text-ink">
                Dispatch
              </span>
              <span className="rounded-md bg-signal/15 px-1.5 py-[3px] font-mono text-[11px] font-semibold leading-none text-signal-deep">
                AI
              </span>
            </span>
          </Link>
        </div>

        <nav
          aria-label="Primary"
          className="flex-1 overflow-y-auto overflow-x-hidden px-3 py-4 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          <div className="space-y-1.5">
            {visibleNavItems.map((item) => {
              const PhIcon = resolvePhosphorIcon(item.href);
              const active = isNavActive(item.href);
              const isCallsItem = item.href === "/clinic/calls";
              const showMissed = isCallsItem && missedCallsCount > 0;

              return (
                <React.Fragment key={item.href}>
                  <Link
                    href={item.href}
                    onClick={onCloseMobile}
                    title={!expanded ? item.label : undefined}
                    aria-current={active ? "page" : undefined}
                    className={navLinkClass(active)}
                  >
                    {active && (
                      <span
                        aria-hidden="true"
                        className="absolute -left-3 top-2 bottom-2 w-[3px] rounded-r-full bg-signal"
                      />
                    )}
                    <PhIcon
                      weight={active ? "fill" : "regular"}
                      size={20}
                      className={`shrink-0 transition-colors ${active ? "text-ink" : "text-neutral-400 group-hover:text-ink"}`}
                    />
                    <span className={labelClass}>{item.label}</span>
                    {showMissed ? (
                      <span
                        className={`ml-auto min-w-[20px] rounded-full bg-rose-500 px-1.5 py-0.5 text-center font-mono text-[11px] font-semibold leading-none text-white ${labelClass}`}
                      >
                        {missedCallsCount}
                      </span>
                    ) : item.badge ? (
                      <span
                        className={`ml-auto rounded-full bg-rose-50 px-1.5 py-0.5 text-[11px] font-medium leading-none text-rose-600 ${labelClass}`}
                      >
                        {item.badge}
                      </span>
                    ) : null}
                    {!expanded && showMissed && (
                      <span className="absolute left-[30px] top-[10px] h-2 w-2 rounded-full bg-rose-500 ring-2 ring-white" />
                    )}
                  </Link>
                  {showMissed && expanded && (
                    <button
                      type="button"
                      onClick={markCallsAsViewed}
                      title="Clear the new missed-call badge. Calls remain in history."
                      className="flex h-7 w-full items-center gap-1.5 rounded-md pl-[46px] pr-2 text-[11.5px] font-medium whitespace-nowrap text-neutral-400 transition-colors hover:text-ink"
                    >
                      <CheckCheck className="h-3.5 w-3.5 shrink-0" />
                      Mark missed calls as seen
                    </button>
                  )}
                </React.Fragment>
              );
            })}
          </div>
        </nav>

        <div className="shrink-0 border-t border-neutral-200/80 px-3 py-3">
          <button
            type="button"
            onClick={() => {
              onCloseMobile();
              setFeedbackOpen(true);
            }}
            title={!expanded ? "Help & Feedback" : undefined}
            className={`${navLinkClass(false)} relative`}
          >
            <LifeBuoy
              size={20}
              className="shrink-0 text-neutral-400 transition-colors group-hover:text-ink"
            />
            <span className={labelClass}>Help &amp; Feedback</span>
          </button>
        </div>
      </aside>

      <FeedbackModal
        isOpen={feedbackOpen}
        onClose={() => setFeedbackOpen(false)}
        pathname={pathname}
      />

      {mobileMenuOpen && (
        <div
          className="ds-overlay z-40 lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}
    </>
  );
}
