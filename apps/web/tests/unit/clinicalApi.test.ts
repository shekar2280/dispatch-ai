import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import {
  fetchClinicalRecord,
  fetchPatientClinicalHistory,
  savePrescription,
  saveVitals,
} from '@/app/clinic/_hooks/clinicalApi';
import { API, server } from './server';

vi.mock('@/lib/supabase/client', () => ({
  createClient: () => ({
    auth: {
      onAuthStateChange: vi.fn(),
      getSession: vi.fn().mockResolvedValue({
        data: { session: { access_token: 't', expires_at: Math.floor(Date.now() / 1000) + 3600 } },
      }),
    },
  }),
}));

const item = { medicine_name: 'Amoxicillin', dosage: '500mg', frequency: '1-0-1', duration: '5 days' };

describe('clinicalApi', () => {
  it('loads prescription and vitals from the combined clinical endpoint', async () => {
    server.use(
      http.get(`${API}/api/v1/appointments/appt-1/clinical`, () =>
        HttpResponse.json({
          appointment_id: 'appt-1',
          vitals: { bp_systolic: 120, bp_diastolic: 80 },
          prescription: { diagnosis: 'Bronchitis', items: [item] },
          updated_at: '2026-12-02T10:00:00Z',
        }),
      ),
    );

    const record = await fetchClinicalRecord('appt-1');

    expect(record.prescription?.appointment_id).toBe('appt-1');
    expect(record.prescription?.diagnosis).toBe('Bronchitis');
    expect(record.prescription?.items).toHaveLength(1);
    expect(record.vitals?.bp_systolic).toBe(120);
  });

  it('treats empty clinical data as nothing recorded yet', async () => {
    server.use(
      http.get(`${API}/api/v1/appointments/appt-2/clinical`, () =>
        HttpResponse.json({ appointment_id: 'appt-2', vitals: null, prescription: null }),
      ),
    );

    expect(await fetchClinicalRecord('appt-2')).toEqual({ prescription: null, vitals: null });
  });

  it('saves prescription and vitals through PATCH on the clinical endpoint', async () => {
    const bodies: unknown[] = [];
    server.use(
      http.patch(`${API}/api/v1/appointments/appt-3/clinical`, async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        bodies.push(body);
        return HttpResponse.json({ appointment_id: 'appt-3', ...body, updated_at: '2026-12-02T10:00:00Z' });
      }),
    );

    const rx = await savePrescription('appt-3', { diagnosis: 'Flu', items: [item] });
    const vitals = await saveVitals('appt-3', { pulse_bpm: 72 });

    expect(bodies).toEqual([{ prescription: { diagnosis: 'Flu', items: [item] } }, { vitals: { pulse_bpm: 72 } }]);
    expect(rx.id).toBe('appt-3');
    expect(vitals.pulse_bpm).toBe(72);
  });

  it('builds patient history from visits and skips empty ones', async () => {
    server.use(
      http.get(`${API}/api/v1/patients/pat-1/visits`, () =>
        HttpResponse.json([
          {
            id: 'v1',
            org_id: 'o',
            patient_id: 'pat-1',
            scheduled_at: '2026-12-01T05:00:00Z',
            prescription: { diagnosis: 'Cold', items: [item] },
            vitals: { pulse_bpm: 80 },
          },
          { id: 'v2', org_id: 'o', patient_id: 'pat-1', prescription: null, vitals: null },
        ]),
      ),
    );

    const history = await fetchPatientClinicalHistory('pat-1');

    expect(history.prescriptions.map((p) => p.appointment_id)).toEqual(['v1']);
    expect(history.vitals.map((v) => v.appointment_id)).toEqual(['v1']);
  });
});
