'use client';

import { useQuery } from '@tanstack/react-query';
import { createClient } from '@/lib/supabase/client';
import { httpClient, ApiError } from '@/lib/api/httpClient';

interface MeResponse {
  user: {
    id: string;
    email: string;
    full_name: string | null;
    org_id: string | null;
    role: string | null;
    is_active: boolean;
    is_platform_admin: boolean;
  } | null;
  org: Record<string, any> | null;
  subscription: Record<string, any> | null;
}

async function fetchClinicBootstrap() {
  const supabase = createClient();
  const { data: { session } } = await supabase.auth.getSession();
  let authUser = session?.user;
  if (!authUser) {
    const { data: { user: fetchedUser }, error: authError } = await supabase.auth.getUser();
    if (authError || !fetchedUser) throw new ApiError(401, 'Please sign in to your clinic.');
    authUser = fetchedUser;
  }

  const res = await httpClient.get<MeResponse>('/api/v1/auth/me');
  if (!res?.user?.org_id || !res.org) {
    throw new ApiError(403, 'No active clinic organization was found.', {
      reason: res?.user?.is_platform_admin ? 'platform_admin' : 'no_clinic',
    });
  }

  const user = res.user;
  const org = res.org;
  const orgId = user.org_id;

  const membership = {
    id: user.id,
    user_id: user.id,
    org_id: orgId,
    role: user.role,
    full_name: user.full_name,
    display_name: user.full_name,
    organizations: org,
  };

  return {
    user,
    membership,
    organization: org,
    subscription: res.subscription,
    role: user.role === 'staff' || user.role === 'receptionist' ? ('receptionist' as const) : ('doctor' as const),
    isSuperAdmin: Boolean(user.is_platform_admin),
  };
}

export function useClinicBootstrap() {
  return useQuery({
    queryKey: ['clinic-bootstrap'],
    queryFn: fetchClinicBootstrap,
    staleTime: Infinity,
    retry: false,
  });
}
