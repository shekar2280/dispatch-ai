'use client';

import { useCallback } from 'react';
import { formatMoney } from '@/lib/money';
import { useClinicBootstrap } from './useClinicBootstrap';

export function useClinicCurrencyCode(): string {
  const bootstrap = useClinicBootstrap();
  return (bootstrap.data?.organization?.currency_code as string | undefined) || '';
}

export function useMoneyFormatter(): (amount: number | null | undefined) => string {
  const currencyCode = useClinicCurrencyCode();
  return useCallback(
    (amount: number | null | undefined) => formatMoney(amount, currencyCode),
    [currencyCode]
  );
}
