'use client';

import React, { useEffect, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Buildings, MagnifyingGlass, Phone, SignIn, UserCircle } from '@phosphor-icons/react';
import { useAdminSearch } from '../_hooks/useAdminQueries';
import { cx, useFocusTrap } from './ui';

export interface PaletteLink {
  label: string;
  href: string;
}

const KIND_ICON = { clinic: Buildings, user: UserCircle, call: Phone, page: SignIn } as const;

export function CommandPalette({
  open,
  onClose,
  pages,
}: {
  open: boolean;
  onClose: () => void;
  pages: PaletteLink[];
}) {
  const router = useRouter();
  const [q, setQ] = useState('');
  const [debounced, setDebounced] = useState('');
  const [cursor, setCursor] = useState(0);
  const ref = useFocusTrap(open, onClose);
  const { data, isFetching } = useAdminSearch(debounced);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 180);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    if (open) {
      setQ('');
      setCursor(0);
    }
  }, [open]);

  const results = useMemo(() => {
    const term = q.trim().toLowerCase();
    const pageHits = pages
      .filter((p) => !term || p.label.toLowerCase().includes(term))
      .map((p) => ({ kind: 'page' as const, id: p.href, title: p.label, subtitle: 'Go to page', href: p.href }));
    const remote = term.length >= 2 ? data?.hits ?? [] : [];
    return [...remote, ...pageHits].slice(0, 14);
  }, [q, pages, data]);

  useEffect(() => setCursor(0), [results.length]);

  if (!open) return null;

  const go = (href: string) => {
    onClose();
    router.push(href);
  };

  return (
    <div className="fixed inset-0 z-[70] flex items-start justify-center px-4 pt-[12vh]">
      <button type="button" aria-label="Close search" onClick={onClose} className="absolute inset-0 bg-[#1A1A17]/25" />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label="Search the platform"
        className="relative w-full max-w-xl overflow-hidden rounded-[14px] border border-[#E8E4DC] bg-white shadow-pop motion-safe:animate-pop-in"
      >
        <label className="flex items-center gap-2 border-b border-[#EFECE6] px-4">
          <MagnifyingGlass size={16} className="text-neutral-400" aria-hidden="true" />
          <span className="sr-only">Search clinics, people, phone numbers or call IDs</span>
          <input
            autoFocus
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') {
                e.preventDefault();
                setCursor((c) => Math.min(results.length - 1, c + 1));
              } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                setCursor((c) => Math.max(0, c - 1));
              } else if (e.key === 'Enter' && results[cursor]) {
                e.preventDefault();
                go(results[cursor].href);
              }
            }}
            role="combobox"
            aria-expanded="true"
            aria-controls="admin-palette-results"
            aria-activedescendant={results[cursor] ? `palette-${cursor}` : undefined}
            placeholder="Clinic, email, caller phone or call ID"
            className="h-12 flex-1 bg-transparent text-[14px] text-ink placeholder:text-neutral-400 focus:outline-none"
          />
          {isFetching && <span className="text-[12px] text-neutral-400">Searching…</span>}
        </label>
        <ul id="admin-palette-results" role="listbox" className="max-h-[360px] overflow-y-auto p-1.5">
          {results.length === 0 && (
            <li className="px-3 py-6 text-center text-[13px] text-neutral-500">
              Nothing matches. Search by clinic name, email, caller phone, or the first characters of a call ID.
            </li>
          )}
          {results.map((r, i) => {
            const Icon = KIND_ICON[r.kind];
            return (
              <li
                key={`${r.kind}-${r.id}`}
                id={`palette-${i}`}
                role="option"
                aria-selected={i === cursor}
                onMouseEnter={() => setCursor(i)}
                onClick={() => go(r.href)}
                className={cx(
                  'flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2',
                  i === cursor ? 'bg-[#F4F1EB]' : '',
                )}
              >
                <Icon size={16} className="shrink-0 text-neutral-500" aria-hidden="true" />
                <div className="min-w-0">
                  <p className={cx('truncate text-[13.5px] text-ink', r.kind === 'call' && 'font-mono text-[13px]')}>{r.title}</p>
                  <p className="truncate text-[12px] text-neutral-500">{r.subtitle}</p>
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
