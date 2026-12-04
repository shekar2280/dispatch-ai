import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import type { ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import {
  useBookAppointmentMutation,
  useCollectClinicFeeMutation,
  useRescheduleAppointmentMutation,
} from '@/app/clinic/_hooks/useClinicMutations';
import { API, server } from './server';

vi.mock('@/lib/supabase/client', () => ({
  createClient: () => ({
    auth: {
      onAuthStateChange: vi.fn(),
      getSession: vi.fn().mockResolvedValue({ data: { session: null } }),
    },
  }),
}));

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false }, queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function captureBody(method: 'post' | 'patch', path: string) {
  const bodies: Record<string, unknown>[] = [];
  server.use(
    http[method](`${API}${path}`, async ({ request }) => {
      bodies.push((await request.json()) as Record<string, unknown>);
      return HttpResponse.json({ id: 'visit-1', status: 'scheduled' });
    }),
  );
  return bodies;
}

describe('clinic mutations send what the API expects', () => {
  it('books using the clinic wall-clock time, not the browser timezone', async () => {
    const bodies = captureBody('post', '/api/v1/appointments/book');
    const { result } = renderHook(() => useBookAppointmentMutation('org-1'), { wrapper });

    await act(() =>
      result.current.mutateAsync({
        patient_name: 'Asha Rao',
        patient_phone: '+919800000001',
        appointment_date: '2026-12-05',
        appointment_time: '02:30 PM',
        doctor_id: 'doc-1',
      } as Parameters<typeof result.current.mutateAsync>[0]),
    );

    expect(bodies[0]).toMatchObject({
      patient_name: 'Asha Rao',
      patient_phone: '+919800000001',
      doctor_id: 'doc-1',
      scheduled_at: '2026-12-05T14:30:00',
    });
  });

  it('reschedules using the clinic wall-clock time', async () => {
    const bodies = captureBody('patch', '/api/v1/appointments/visit-1/reschedule');
    const { result } = renderHook(() => useRescheduleAppointmentMutation('org-1'), { wrapper });

    await act(() =>
      result.current.mutateAsync({ appointmentId: 'visit-1', new_date: '2026-12-06', new_time: '12:15 AM' } as Parameters<
        typeof result.current.mutateAsync
      >[0]),
    );

    expect(bodies[0]).toEqual({ scheduled_at: '2026-12-06T00:15:00' });
  });

  it('collects a fee with the amount, method and a retry-safe idempotency key', async () => {
    const bodies = captureBody('patch', '/api/v1/appointments/visit-1/collect-fee');
    const { result } = renderHook(() => useCollectClinicFeeMutation('org-1'), { wrapper });

    await act(() =>
      result.current.mutateAsync({
        appointmentId: 'visit-1',
        amountReceived: 300,
        paymentMethod: 'UPI',
        reference: 'UPI-778812',
        billItems: [{ name: 'Consultation', unit_price: 300, quantity: 1, amount: 300 }],
      } as Parameters<typeof result.current.mutateAsync>[0]),
    );
    await act(() =>
      result.current.mutateAsync({ appointmentId: 'visit-1', amountReceived: 100, paymentMethod: 'Cash' } as Parameters<
        typeof result.current.mutateAsync
      >[0]),
    );

    expect(bodies[0]).toMatchObject({
      amount_received: 300,
      payment_method: 'UPI',
      reference: 'UPI-778812',
      bill_items: [{ name: 'Consultation', unit_price: 300, quantity: 1, amount: 300 }],
    });
    expect(typeof bodies[0].idempotency_key).toBe('string');
    expect(bodies[0].idempotency_key).not.toBe(bodies[1].idempotency_key);
  });

  it('reuses the idempotency key the caller supplies so a retry is not charged twice', async () => {
    const bodies = captureBody('patch', '/api/v1/appointments/visit-1/collect-fee');
    const { result } = renderHook(() => useCollectClinicFeeMutation('org-1'), { wrapper });
    const payment = { appointmentId: 'visit-1', amountReceived: 200, paymentMethod: 'Cash', idempotencyKey: 'tap-1' };

    await act(() => result.current.mutateAsync(payment as Parameters<typeof result.current.mutateAsync>[0]));
    await act(() => result.current.mutateAsync(payment as Parameters<typeof result.current.mutateAsync>[0]));

    expect(bodies.map(body => body.idempotency_key)).toEqual(['tap-1', 'tap-1']);
  });
});
