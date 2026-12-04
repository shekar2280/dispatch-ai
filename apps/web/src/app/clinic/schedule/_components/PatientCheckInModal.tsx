 'use client';
import React, {useEffect, useMemo, useState} from 'react';
import {ChevronDown} from 'lucide-react';
import {useClinicDoctors, useClinicIntakeSchema, useClinicServices} from '../../_hooks/useClinicQueries';
import {useClinicStore} from '../../store';
import {AppointmentItem} from '../../types';
import PatientIntakeFields, {type CustomFieldValues, IntakeValues, validIntake, calculateAgeFromDob} from '../../_components/PatientIntakeFields';
import {CHIEF_COMPLAINT_OPTIONS} from '../../_components/chiefComplaints';

const OTHER_REASON = 'Other';

interface CheckInPayload {
  appointmentId: string;
  doctor_id?: string;
  patient_name: string;
  patient_phone: string;
  gender?: string;
  blood_group?: string;
  address?: string;
  dob?: string;
  reported_age?: number;
  age_unit: 'years' | 'months';
  chief_complaint?: string;
  custom_fields?: CustomFieldValues;
}
export default function PatientCheckInModal({isOpen, appointment, onClose, onConfirm, isSubmitting}: {
  isOpen: boolean; appointment: AppointmentItem | null; onClose: () => void;
  onConfirm: (payload: CheckInPayload) => Promise<void>; isSubmitting?: boolean;
}) {
  const [value, setValue] = useState<IntakeValues>({name: '', phone: '', dob: '', age: '', ageUnit: 'years'});
  const orgId = useClinicStore(s => s.orgId);
  const {data: doctors = [], isPending: doctorsLoading, isError: doctorsError, refetch: retryDoctors} = useClinicDoctors(orgId);
  const clinicServices = useClinicServices(orgId);
  const intakeSchema = useClinicIntakeSchema(orgId);
  const reasonOptions = useMemo<string[]>(() => {
    const labels = clinicServices.length > 0
      ? clinicServices.map(s => s.label)
      : CHIEF_COMPLAINT_OPTIONS.filter(o => o !== OTHER_REASON);
    return [...labels, OTHER_REASON];
  }, [clinicServices]);
  const [complaint, setComplaint] = useState('');
  const [complaintOther, setComplaintOther] = useState('');
  const [error, setError] = useState('');
  useEffect(() => {
    if (!isOpen || !appointment) return;
    const initialDob = appointment.dob || '';
    const initialAge = initialDob ? calculateAgeFromDob(initialDob) : (appointment.reported_age == null ? '' : String(appointment.reported_age));
    const initialCustom: CustomFieldValues = {};
    if (appointment.custom_fields && typeof appointment.custom_fields === 'object') {
      for (const [k, v] of Object.entries(appointment.custom_fields)) {
        if (v !== null && v !== undefined) initialCustom[k] = v;
      }
    }
    setValue({name: appointment.patient_name, phone: appointment.patient_phone, dob: initialDob, age: initialAge, ageUnit: appointment.age_unit || 'years', gender: appointment.gender?.toLowerCase() || '', bloodGroup: appointment.blood_group || '', address: appointment.address || '', customFields: initialCustom});
    setError('');
  }, [appointment, isOpen]);

  useEffect(() => {
    if (!isOpen || !appointment) return;
    const existingComplaint = appointment.chief_complaint || reasonOptions[0] || 'General Consultation';
    const matchesPreset = reasonOptions.includes(existingComplaint);
    setComplaint(matchesPreset ? existingComplaint : OTHER_REASON);
    setComplaintOther(!matchesPreset ? existingComplaint : '');
  }, [appointment, isOpen, reasonOptions]);

  const resolvedComplaint = complaint === OTHER_REASON ? complaintOther.trim() : complaint;
  const intakeValid = useMemo(() => validIntake(value, true, intakeSchema), [value, intakeSchema]);
  const complaintValid = resolvedComplaint.length > 0;
  const canSubmit = Boolean(appointment && doctors && !isSubmitting && intakeValid && complaintValid);

  if (!isOpen || !appointment) return null;
  const doctorId = appointment.doctor_id || doctors[0]?.id || '';

  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/50 backdrop-blur-sm p-4"><form role="dialog" aria-modal="true" aria-label="Verify patient and check in" className="ds-dialog max-h-[calc(100dvh-2rem)] w-full max-w-lg animate-pop-in space-y-5 overflow-y-auto p-5 sm:p-6" onSubmit={async e => {
    e.preventDefault();
    if (!doctorId || !canSubmit) return;
    try {
      await onConfirm({appointmentId: appointment.id, doctor_id: doctorId || undefined, patient_name: value.name.trim(), patient_phone: value.phone.trim(), dob: value.dob || undefined, reported_age: value.dob ? undefined : Number(value.age), age_unit: value.ageUnit, gender: value.gender || undefined, blood_group: value.bloodGroup || undefined, address: value.address?.trim() || undefined, chief_complaint: resolvedComplaint, custom_fields: value.customFields && Object.keys(value.customFields).length ? value.customFields : undefined});
      onClose();
    } catch (err: any) {
      const detail = err?.data?.detail ?? err?.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : detail?.message || err?.message || 'Check-in failed');
    }
  }}>
    <h2 className="font-display text-lg font-semibold tracking-[-0.02em] text-ink">Verify patient and check in</h2>
    <p className="text-xs text-neutral-500">Confirm the patient is here, complete any missing intake details, then add them to today&apos;s queue. Billing follows consultation.</p>
    <PatientIntakeFields value={value} intakeSchema={intakeSchema} onChange={nextValue => { setValue(nextValue); if (error) setError(''); }} />
    <div>
      <label className="block text-xs font-semibold text-neutral-700" htmlFor="checkin-complaint">Reason for visit <span className="text-rose-600">*</span></label>
      <div className="relative mt-1.5">
        <select id="checkin-complaint" required value={complaint} onChange={e => setComplaint(e.target.value)} className="ds-input h-10 w-full appearance-none pr-9">
          <option value="">Select a reason…</option>
          {reasonOptions.map(opt => <option key={opt} value={opt}>{opt}</option>)}
        </select>
        <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
      </div>
      {complaint === OTHER_REASON && (
        <input autoFocus required value={complaintOther} onChange={e => setComplaintOther(e.target.value)} placeholder="Describe reason for visit" maxLength={120} className="ds-input mt-2 h-10" />
      )}
    </div>
    {error && <p role="alert" className="text-xs text-rose-700">{error}</p>}
    {!doctorId && doctorsLoading && <p role="status" className="text-xs text-neutral-500">Loading clinic details…</p>}
    {!doctorId && doctorsError && <p role="alert" className="text-xs text-rose-700">Unable to load clinic details. <button type="button" onClick={() => retryDoctors()} className="underline">Retry</button></p>}
    {!doctorId && !doctorsLoading && !doctorsError && <p role="alert" className="text-xs text-rose-700">No active doctor is configured for this clinic. Check the clinic’s staff settings.</p>}
    <div className="flex justify-end gap-3"><button type="button" disabled={isSubmitting} onClick={onClose} className="ds-btn ds-btn-secondary">Cancel</button><button disabled={!canSubmit || !doctorId} className="ds-btn ds-btn-primary">{isSubmitting ? 'Checking in…' : 'Check in and join queue'}</button></div>
  </form></div>;
}
