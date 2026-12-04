import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import type { ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { useClinicIntakeSchema, useClinicServices } from '@/app/clinic/_hooks/useClinicQueries';
import PatientCheckInModal from '@/app/clinic/schedule/_components/PatientCheckInModal';
import { useClinicStore } from '@/app/clinic/store';
import type { AppointmentItem } from '@/app/clinic/types';
import { API, server } from './server';

vi.mock('@/lib/supabase/client', () => ({
  createClient: () => ({
    auth: {
      onAuthStateChange: vi.fn(),
      getSession: vi.fn().mockResolvedValue({ data: { session: null } }),
    },
  }),
}));

function makeWrapper() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  };
}

describe('PatientCheckInModal & clinic query stability', () => {
  it('keeps useClinicServices and useClinicIntakeSchema referentially stable across rerenders', async () => {
    server.use(
      http.get(`${API}/api/v1/org/org-stable`, () =>
        HttpResponse.json({
          services_offered: [{ id: 'srv-1', label: 'General Checkup', active: true }],
          intake_schema: { core: { dob: 'optional', gender: 'optional', blood_group: 'hidden', address: 'hidden' }, custom: [] },
        }),
      ),
    );
    const wrapper = makeWrapper();
    const { result, rerender } = renderHook(
      () => ({
        services: useClinicServices('org-stable'),
        schema: useClinicIntakeSchema('org-stable'),
      }),
      { wrapper },
    );

    await waitFor(() => expect(result.current.services).toHaveLength(1));
    const firstServices = result.current.services;
    const firstSchema = result.current.schema;
    rerender();
    expect(result.current.services).toBe(firstServices);
    expect(result.current.schema).toBe(firstSchema);
  });

  it('opens without infinite loop and allows check-in with DOB while gender is optional', async () => {
    useClinicStore.setState({ orgId: 'org-checkin' });
    server.use(
      http.get(`${API}/api/v1/org/org-checkin`, () =>
        HttpResponse.json({
          services_offered: [{ id: 'srv-1', label: 'General Checkup', active: true }],
          intake_schema: { core: { dob: 'optional', gender: 'optional', blood_group: 'hidden', address: 'hidden' }, custom: [] },
        }),
      ),
      http.get(`${API}/api/v1/appointments/doctors`, () =>
        HttpResponse.json([{ id: 'doc-1', name: 'Dr. Rao', specialization: 'General', active: true }]),
      ),
    );

    const appointment: AppointmentItem = {
      id: 'appt-1',
      patient_id: 'pat-1',
      patient_name: 'Rohan Joshi',
      patient_phone: '+919876543210',
      doctor_id: 'doc-1',
      scheduled_at: '2026-12-03T10:00:00Z',
      status: 'scheduled',
      source: 'ai_voice',
      payment_status: 'pending',
      fee: 500,
      chief_complaint: 'General Checkup',
    };

    const onConfirm = vi.fn().mockResolvedValue(undefined);
    const onClose = vi.fn();
    const wrapper = makeWrapper();

    render(
      <PatientCheckInModal
        isOpen
        appointment={appointment}
        onClose={onClose}
        onConfirm={onConfirm}
      />,
      { wrapper },
    );

    const ageInput = await screen.findByLabelText('Age');
    fireEvent.change(ageInput, { target: { value: '30' } });

    const submitBtn = screen.getByRole('button', { name: /check in and join queue/i });
    await waitFor(() => expect(submitBtn).not.toBeDisabled());

    fireEvent.click(submitBtn);
    await waitFor(() => expect(onConfirm).toHaveBeenCalledTimes(1));
    expect(onConfirm).toHaveBeenCalledWith(
      expect.objectContaining({
        appointmentId: 'appt-1',
        patient_name: 'Rohan Joshi',
        reported_age: 30,
        gender: undefined,
      }),
    );
  });
});
