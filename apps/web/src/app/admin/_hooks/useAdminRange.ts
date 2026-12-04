'use client';

import { useCallback } from 'react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import type { RangeKey } from './useAdminQueries';

export const RANGES: RangeKey[] = ['24h', '7d', '30d'];

export function parseRange(value: string | null | undefined, fallback: RangeKey = '7d'): RangeKey {
  return RANGES.includes(value as RangeKey) ? (value as RangeKey) : fallback;
}

export function useSearchParam() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const set = useCallback(
    (updates: Record<string, string | null | undefined>) => {
      const next = new URLSearchParams(params.toString());
      for (const [key, value] of Object.entries(updates)) {
        if (value === null || value === undefined || value === '') next.delete(key);
        else next.set(key, value);
      }
      const query = next.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [params, pathname, router],
  );
  return { params, set };
}

export function useAdminRange(fallback: RangeKey = '7d') {
  const { params, set } = useSearchParam();
  const range = parseRange(params.get('range'), fallback);
  const setRange = useCallback((value: RangeKey) => set({ range: value }), [set]);
  return { range, setRange };
}
