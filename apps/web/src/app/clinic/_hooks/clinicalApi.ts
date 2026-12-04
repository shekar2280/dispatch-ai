import { httpClient } from '@/lib/api/httpClient';
import { API_BASE_URL } from '@/lib/constants';
import { createClient } from '@/lib/supabase/client';
import { ClinicalVitals, Prescription, PrescriptionMedication } from '../types';

interface RawPrescription {
  diagnosis?: string | null;
  clinical_notes?: string | null;
  follow_up_date?: string | null;
  follow_up_instructions?: string | null;
  items?: PrescriptionMedication[];
}

interface ClinicalRecord {
  appointment_id: string;
  notes?: string | null;
  vitals?: ClinicalVitals | null;
  prescription?: RawPrescription | null;
  updated_at?: string | null;
}

interface VisitRecord {
  id: string;
  org_id: string;
  patient_id: string;
  doctor_id?: string | null;
  scheduled_at?: string | null;
  vitals?: ClinicalVitals | null;
  prescription?: RawPrescription | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export type PrescriptionInput = RawPrescription & { items: PrescriptionMedication[] };

function hasContent(raw: RawPrescription | null | undefined): raw is RawPrescription {
  return Boolean(raw && ((raw.items && raw.items.length > 0) || raw.diagnosis || raw.clinical_notes));
}

function hasVitals(vitals: ClinicalVitals | null | undefined): vitals is ClinicalVitals {
  return Boolean(vitals && Object.values(vitals).some((v) => v !== null && v !== undefined && v !== ''));
}

function toPrescription(
  appointmentId: string,
  raw: RawPrescription,
  extra: { org_id?: string; patient_id?: string; doctor_id?: string | null; at?: string | null } = {},
): Prescription {
  const at = extra.at || new Date().toISOString();
  return {
    id: appointmentId,
    org_id: extra.org_id || '',
    appointment_id: appointmentId,
    patient_id: extra.patient_id || '',
    doctor_id: extra.doctor_id ?? null,
    diagnosis: raw.diagnosis ?? null,
    clinical_notes: raw.clinical_notes ?? null,
    follow_up_date: raw.follow_up_date ?? null,
    follow_up_instructions: raw.follow_up_instructions ?? null,
    is_printed: false,
    created_at: at,
    updated_at: at,
    items: raw.items || [],
  };
}

export async function fetchClinicalRecord(
  appointmentId: string,
): Promise<{ prescription: Prescription | null; vitals: ClinicalVitals | null }> {
  const record = await httpClient.get<ClinicalRecord>(`/api/v1/appointments/${appointmentId}/clinical`);
  return {
    prescription: hasContent(record.prescription)
      ? toPrescription(appointmentId, record.prescription, { at: record.updated_at })
      : null,
    vitals: hasVitals(record.vitals) ? { ...record.vitals, appointment_id: appointmentId } : null,
  };
}

export async function savePrescription(appointmentId: string, input: PrescriptionInput): Promise<Prescription> {
  const record = await httpClient.patch<ClinicalRecord>(`/api/v1/appointments/${appointmentId}/clinical`, {
    prescription: input,
  });
  return toPrescription(appointmentId, record.prescription || input, { at: record.updated_at });
}

export async function saveVitals(appointmentId: string, vitals: ClinicalVitals): Promise<ClinicalVitals> {
  const record = await httpClient.patch<ClinicalRecord>(`/api/v1/appointments/${appointmentId}/clinical`, {
    vitals,
  });
  return { ...(record.vitals || vitals), appointment_id: appointmentId, recorded_at: record.updated_at || undefined };
}

export async function fetchPatientClinicalHistory(
  patientId: string,
): Promise<{ prescriptions: Prescription[]; vitals: ClinicalVitals[] }> {
  const visits = await httpClient.get<VisitRecord[]>(`/api/v1/patients/${patientId}/visits`);
  const prescriptions: Prescription[] = [];
  const vitals: ClinicalVitals[] = [];
  for (const visit of visits) {
    const at = visit.updated_at || visit.scheduled_at || visit.created_at;
    if (hasContent(visit.prescription)) {
      prescriptions.push(
        toPrescription(visit.id, visit.prescription, {
          org_id: visit.org_id,
          patient_id: visit.patient_id,
          doctor_id: visit.doctor_id,
          at: visit.scheduled_at || at,
        }),
      );
    }
    if (hasVitals(visit.vitals)) {
      vitals.push({ ...visit.vitals, appointment_id: visit.id, recorded_at: visit.scheduled_at || at || undefined });
    }
  }
  return { prescriptions, vitals };
}

export async function downloadPrescriptionPdf(appointmentId: string, orgId?: string | null): Promise<void> {
  const { data } = await createClient().auth.getSession();
  const headers: Record<string, string> = {};
  if (data.session?.access_token) headers['Authorization'] = `Bearer ${data.session.access_token}`;
  if (orgId) headers['X-Org-Id'] = orgId;
  const res = await fetch(`${API_BASE_URL}/api/v1/appointments/${appointmentId}/prescription/pdf`, { headers });
  if (!res.ok) throw new Error('Failed to generate prescription PDF');
  const url = window.URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = `Prescription-${appointmentId.slice(0, 8)}.pdf`;
  document.body.appendChild(a);
  a.click();
  window.URL.revokeObjectURL(url);
  document.body.removeChild(a);
}
