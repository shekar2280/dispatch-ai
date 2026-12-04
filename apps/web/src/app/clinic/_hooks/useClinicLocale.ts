'use client';

import { getCountryProfile } from '@/lib/country-metadata';
import { useClinicBootstrap } from './useClinicBootstrap';

export function useClinicCountryCode(): string {
  const bootstrap = useClinicBootstrap();
  return (bootstrap.data?.organization?.country_code as string | undefined) || '';
}

export function useClinicDialCode(): string {
  const countryCode = useClinicCountryCode();
  return countryCode ? getCountryProfile(countryCode).phoneCode : '';
}
