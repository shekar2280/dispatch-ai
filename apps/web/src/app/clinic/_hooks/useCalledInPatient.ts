import { useCallback } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { httpClient } from '@/lib/api/httpClient';
import { pushToast } from '../_components/toast';

interface CalledInResponse {
  appointment_id: string | null;
  called_in_at: string | null;
}

export const calledInQueryKey = (orgId: string | null | undefined) => ['clinic', 'called-in', orgId] as const;

export function useCalledInPatient(orgId: string | null | undefined) {
  const queryClient = useQueryClient();
  const key = calledInQueryKey(orgId);

  const { data } = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => httpClient.get<CalledInResponse>('/api/v1/appointments/called-in', { orgId, signal }),
    enabled: Boolean(orgId),
    staleTime: 1000 * 15,
  });

  const mutation = useMutation({
    mutationFn: (appointmentId: string | null) =>
      httpClient.put<CalledInResponse>('/api/v1/appointments/called-in', { appointment_id: appointmentId }, { orgId }),
    onMutate: async (appointmentId) => {
      await queryClient.cancelQueries({ queryKey: key });
      const previous = queryClient.getQueryData<CalledInResponse>(key);
      queryClient.setQueryData<CalledInResponse>(key, {
        appointment_id: appointmentId,
        called_in_at: appointmentId ? new Date().toISOString() : null,
      });
      return { previous };
    },
    onError: (error, _id, context) => {
      queryClient.setQueryData(key, context?.previous);
      pushToast(error instanceof Error ? error.message : 'Could not update who is in the room', 'error');
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: key });
      void queryClient.invalidateQueries({ queryKey: ['clinic', 'dashboard', orgId] });
    },
  });

  const setCalledInId = useCallback(
    (appointmentId: string | null) => {
      if (!orgId) return;
      mutation.mutate(appointmentId);
    },
    [mutation, orgId],
  );

  return [data?.appointment_id ?? null, setCalledInId] as const;
}
