'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ArrowRight, CalendarDays, ChevronDown, UserRound, X } from 'lucide-react';
import { useClinicStore } from '../store';
import { useAddWalkInMutation, useBookAppointmentMutation } from '../_hooks/useClinicMutations';
import { useArrivalOptions, usePatientLookup, useClinicDoctors, useClinicTimezone, useClinicServices, useClinicIntakeSchema } from '../_hooks/useClinicQueries';
import { useClinicDialCode } from '../_hooks/useClinicLocale';
import { ClinicCalendarPopover } from './ClinicCalendarPopover';
import PatientIntakeFields, { IntakeValues, validIntake, calculateAgeFromDob } from './PatientIntakeFields';
import { CHIEF_COMPLAINT_OPTIONS, validatePhoneInput } from './chiefComplaints';
import { pushToast, resolveToast } from './toast';

const emptyIntake = (): IntakeValues => ({ name: '', phone: '', dob: '', age: '', ageUnit: 'years' });
const fieldClass = 'ds-input mt-1.5 h-10';
const labelClass = 'text-xs font-semibold text-neutral-700';

export function QuickBookingModal() {
  const store = useClinicStore();
  const isOpen = store.isBookingModalOpen;
  const timezone = useClinicTimezone(store.orgId);
  const today = timezone ? new Intl.DateTimeFormat('en-CA', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date()) : '';
  const [value, setValue] = useState<IntakeValues>(emptyIntake);
  const [patientId, setPatientId] = useState<string>();
  const [date, setDate] = useState('');
  const [time, setTime] = useState('');
  const [selectedDoctorId, setSelectedDoctorId] = useState('');
  const [complaint, setComplaint] = useState('');
  const [complaintOther, setComplaintOther] = useState('');
  const [error, setError] = useState('');
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [phoneBlurred, setPhoneBlurred] = useState(false);
  const dialCode = useClinicDialCode();
  const clinicServices = useClinicServices(store.orgId);
  const intakeSchema = useClinicIntakeSchema(store.orgId);
  const reasonOptions = useMemo<string[]>(() => {
    const labels = clinicServices.length > 0
      ? clinicServices.map(s => s.label)
      : CHIEF_COMPLAINT_OPTIONS.filter(o => o !== 'Other');
    return [...labels, 'Other'];
  }, [clinicServices]);
  const phoneCheck = useMemo(() => validatePhoneInput(value.phone, dialCode), [value.phone, dialCode]);
  const lookupPhone = phoneCheck.ok ? phoneCheck.normalized : value.phone;
  const phoneValid = phoneCheck.ok;
  const phoneTouched = value.phone.length > 0;
  const showPhoneError = phoneTouched && !phoneValid && (phoneBlurred || submitAttempted);
  const [calendarOpen, setCalendarOpen] = useState(false);
  const isTodayVisit = date === today;
  const walkin = store.bookingModalType === 'Walk-in' && isTodayVisit;
  const slotBooking = !!store.bookingInitialDate && !!store.bookingInitialTime;
  const { data: doctors = [], isPending: doctorsLoading, isError: doctorsError, refetch: retryDoctors } = useClinicDoctors(store.orgId, isOpen);
  const doctorId = selectedDoctorId || doctors[0]?.id || '';
  const { data: matches = [] } = usePatientLookup(store.orgId, lookupPhone, value.name, isOpen);
  const { data: slots, isFetching: slotsLoading, isError: slotsError, refetch: retrySlots } = useArrivalOptions(store.orgId, date, doctorId, !walkin && isOpen);
  const add = useAddWalkInMutation(store.orgId);
  const book = useBookAppointmentMutation(store.orgId);
  const pending = add.isPending || book.isPending;

  const prevOpenRef = useRef(false);

  useEffect(() => {
    const justOpened = isOpen && !prevOpenRef.current;
    prevOpenRef.current = isOpen;

    if (!justOpened) return;

    const followUp = store.followUpVisit;
    setValue(followUp ? { ...emptyIntake(), name: followUp.patient_name, phone: followUp.patient_phone } : emptyIntake());
    setPatientId(followUp?.patient_id);
    setDate(store.bookingInitialDate || (store.bookingModalType === 'Walk-in' ? today : ''));
    setTime(store.bookingInitialTime || '');
    setSelectedDoctorId('');
    setComplaint('');
    setComplaintOther('');
    setCalendarOpen(false);
    setError('');
    setSubmitAttempted(false);
    setPhoneBlurred(false);
  }, [isOpen, store.bookingInitialDate, store.bookingInitialTime, store.bookingModalType, store.followUpVisit, today]);


  if (!isOpen) return null;

  const selectMode = (mode: 'Pre-booked' | 'Walk-in') => {
    if (pending) return;
    if (mode === 'Walk-in' && store.followUpVisit) store.setFollowUpVisit(null);
    store.setBookingModalType(mode);
    setCalendarOpen(false);
    setDate(mode === 'Walk-in' ? today : '');
    setTime('');
    setError('');
  };

  const selectDate = (nextDate: string) => {
    setCalendarOpen(false);
    setDate(nextDate);
    setTime('');
    if (nextDate !== today) store.setBookingModalType('Pre-booked');
    setError('');
  };

  const selectedDateLabel = date ? new Date(`${date}T12:00:00`).toLocaleDateString(undefined, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  }) : 'Choose a date';

  const resolvedComplaint = complaint === 'Other' ? complaintOther.trim() : complaint;
  const invalidIssues: string[] = [];
  const missingIssues: string[] = [];
  if (!timezone) missingIssues.push('Clinic timezone is still loading.');
  if (!walkin && !date) missingIssues.push('Pick a visit date.');
  if (!walkin && date && !time) missingIssues.push('Choose an arrival time for this date.');
  if (!walkin && date && time && !(slots?.available_slots ?? []).includes(time) && !slotsLoading && !slotsError) {
    invalidIssues.push('The chosen time is no longer available — pick another.');
  }
  if (!doctorId && !doctorsError) missingIssues.push('No active doctor is set for this clinic.');
  if (!value.name.trim()) missingIssues.push('Enter the patient’s name.');
  if (value.phone.trim().length > 0 && !phoneValid && !phoneCheck.ok) {
    invalidIssues.push(phoneCheck.error);
  } else if (value.phone.trim().length === 0) {
    missingIssues.push('Phone number is required.');
  }
  if (walkin && !validIntake(value, true, intakeSchema)) {
    if (!value.dob && !(value.age.trim() && Number(value.age) >= 0)) missingIssues.push('Add the patient’s age or date of birth.');
    if (intakeSchema.core.dob === 'required' && !value.dob) missingIssues.push('Select the patient’s date of birth.');
    if (intakeSchema.core.gender === 'required' && !value.gender) missingIssues.push('Select the patient’s gender.');
    if (intakeSchema.core.blood_group === 'required' && !value.bloodGroup) missingIssues.push('Select the patient’s blood group.');
    if (intakeSchema.core.address === 'required' && !value.address?.trim()) missingIssues.push('Enter the patient’s address.');
    (intakeSchema.custom || []).forEach(cf => {
      if (!cf.required) return;
      const v = value.customFields?.[cf.id];
      const ok = cf.type === 'checkbox' ? v === true : v !== undefined && v !== null && String(v).trim().length > 0;
      if (!ok) missingIssues.push(`Complete ${cf.label}.`);
    });
  }
  if (walkin && !resolvedComplaint) missingIssues.push('Choose the reason for visit.');
  if (complaint === 'Other' && !complaintOther.trim()) invalidIssues.push('Describe the reason for visit.');
  const blockingIssues = submitAttempted ? [...missingIssues, ...invalidIssues] : [];
  const showBlockingBanner = blockingIssues.length > 0 && !error;
  const canSubmit = !pending && missingIssues.length === 0 && invalidIssues.length === 0;

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    setSubmitAttempted(true);
    if (!canSubmit) return;
    setError('');
    const normalizedPhone = phoneCheck.ok ? phoneCheck.normalized : value.phone.trim();
    const identity = {
      patient_name: value.name.trim(),
      patient_phone: normalizedPhone,
      patient_id: patientId,
      doctor_id: doctorId,
      chief_complaint: resolvedComplaint || undefined,
      dob: value.dob || undefined,
      reported_age: !value.dob && value.age.trim() ? Number(value.age) : undefined,
      age_unit: value.ageUnit,
      ...(walkin ? {
        gender: value.gender || undefined,
        blood_group: value.bloodGroup || undefined,
        address: value.address?.trim() || undefined,
        custom_fields: value.customFields && Object.keys(value.customFields).length ? value.customFields : undefined,
      } : {}),
    };

    const patientLabel = value.name.trim();
    const toastId = pushToast(walkin ? `Checking in ${patientLabel}…` : `Booking ${patientLabel}…`, 'pending');
    const onOk = () => {
      resolveToast(toastId, walkin ? `${patientLabel} checked in` : `${patientLabel} booked`, 'success');
      store.setBookingModalOpen(false);
    };
    const onFail = (err: any) => {
      const detail = err?.data?.detail ?? err?.response?.data?.detail;
      const msg = typeof detail === 'string' ? detail : detail?.message || err?.message || 'Unable to save visit';
      resolveToast(toastId, msg, 'error');
    };

    if (walkin) {
      add.mutate({ ...identity, appointment_date: today, is_walkin: true, is_arrived: true }, { onSuccess: onOk, onError: onFail });
    } else {
      book.mutate({ ...identity, appointment_date: date, appointment_time: time, previous_visit_id: store.followUpVisit?.id }, { onSuccess: onOk, onError: onFail });
    }
  };

  const availableSlots = slots?.available_slots ?? [];
  const arrivalSlots = slots?.arrival_slots ?? availableSlots.map(time => ({ time, expected_arrivals: 0, demand: 'AVAILABLE' as const }));

  return (
    <div className="ds-overlay z-50 flex items-end justify-center p-0 sm:items-center sm:p-6">
      <form role="dialog" aria-modal="true" aria-labelledby="booking-title" onSubmit={submit} className="ds-dialog flex max-h-[calc(100dvh-1rem)] w-full max-w-lg animate-pop-in flex-col overflow-hidden rounded-b-none sm:max-h-[calc(100dvh-3rem)] sm:rounded-b-3xl">
        <header className="flex items-center gap-3 px-5 pb-4 pt-5 sm:px-6">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-50 ring-1 ring-brand-100">{walkin ? <UserRound className="h-5 w-5 text-brand-600" /> : <CalendarDays className="h-5 w-5 text-brand-600" />}</div>
          <h2 id="booking-title" className="flex-1 font-display text-lg font-semibold tracking-[-0.02em] text-ink">{store.followUpVisit ? 'Book report review' : slotBooking ? 'Book appointment' : walkin ? 'Add walk-in' : 'Book a visit'}</h2>
          <button type="button" disabled={pending} aria-label="Close booking" onClick={() => store.setBookingModalOpen(false)} className="ds-icon-btn"><X className="h-4 w-4" /></button>
        </header>
        {!slotBooking && !store.followUpVisit && <nav className="mx-5 mb-1 grid grid-cols-2 gap-1 rounded-xl bg-neutral-100 p-1 sm:mx-6" aria-label="Visit type">
          {(['Walk-in', 'Pre-booked'] as const).map(mode => <button key={mode} type="button" disabled={pending} onClick={() => selectMode(mode)} aria-pressed={mode === 'Walk-in' ? walkin : !walkin} className={`h-9 rounded-lg text-[13px] font-semibold transition-colors ${(mode === 'Walk-in' ? walkin : !walkin) ? 'bg-white text-ink shadow-xs' : 'text-neutral-500 hover:text-ink'}`}>{mode === 'Walk-in' ? 'Walk-in' : 'Future appointment'}</button>)}
        </nav>}
        <div className={`min-h-0 px-5 py-5 sm:px-6 sm:py-5 ${calendarOpen ? 'overflow-visible' : 'overflow-y-auto [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden'}`}>
          {!walkin && !slotBooking && <section className="mb-4 space-y-3 border-b border-ink/[0.08] pb-4">
            <div className="relative" role="group" aria-label="Visit date picker">
              <span className={labelClass}>Visit date</span>
              <button type="button" disabled={!timezone || pending} aria-label="Visit date" aria-expanded={calendarOpen} onClick={() => setCalendarOpen(!calendarOpen)} className={`${fieldClass} flex items-center justify-between text-left`}><span>{selectedDateLabel}</span><CalendarDays className="h-4 w-4 text-neutral-500" /></button>
              {calendarOpen && <ClinicCalendarPopover selectedDate={date || null} minDate={today} onSelectDate={selectDate} onClose={() => setCalendarOpen(false)} align="left" />}
            </div>
            {doctors.length > 1 && <label className={`${labelClass} block`}>Doctor
              <div className="relative mt-1.5">
                <select value={doctorId} onChange={event => { setSelectedDoctorId(event.target.value); setTime(''); }} className={`${fieldClass} mt-0 w-full appearance-none pr-9`}>
                  {doctors.map(doctor => <option key={doctor.id} value={doctor.id}>{doctor.name}</option>)}
                </select>
                <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
              </div>
            </label>}
            <div>
              <div className="mb-2 flex items-center justify-between text-xs"><span className="font-semibold text-neutral-700">Arrival times</span><span className="text-neutral-600">{date ? selectedDateLabel : 'Select a date'}</span></div>
              <div className="grid max-h-32 grid-cols-3 gap-1.5 overflow-y-auto sm:grid-cols-4" role="radiogroup" aria-label="Arrival time">
                {arrivalSlots.map(slot => <button type="button" role="radio" aria-checked={time === slot.time} key={slot.time} onClick={() => setTime(slot.time)} title={slot.demand === 'BUSY' ? `${slot.expected_arrivals} expected arrivals in this 30-minute window` : 'Recommended arrival time'} className={`relative min-h-10 rounded-lg border font-mono text-xs font-medium transition-colors ${time === slot.time ? 'border-brand-600 bg-brand-600 text-white shadow-xs' : slot.demand === 'BUSY' ? 'border-amber-300 bg-amber-50 text-amber-900 hover:border-amber-500' : 'border-neutral-200 bg-white text-ink hover:border-brand-400 hover:bg-brand-50'}`}><span>{slot.time}</span>{slot.demand === 'BUSY' && <span className="block text-[11px] font-medium leading-3">Busy · {slot.expected_arrivals} expected</span>}</button>)}
              </div>
              {slotsLoading && <div role="status" className="py-2 text-xs text-neutral-600">Checking availability…</div>}
              {!date && <div className="flex items-center gap-2 py-2 text-xs text-neutral-500"><CalendarDays className="h-4 w-4" />Choose a date to view times</div>}
              {date && slotsError && <div role="alert" className="py-3 text-xs text-rose-700">Unable to load times. <button type="button" onClick={() => retrySlots()} className="underline">Retry</button></div>}
              {date && doctorId && !slotsLoading && !slotsError && slots && !availableSlots.length && <div className="py-2 text-xs text-neutral-600">{slots.reason || 'No times available. Choose another date.'}</div>}
              {date && !!slots?.busy_slots?.length && <p className="mt-2 text-[11px] leading-4 text-amber-800">Busy times remain bookable when needed. Offer a time without a Busy label first.</p>}
              {date && <p className="mt-2 text-[11px] leading-4 text-neutral-500">This is an expected arrival time. The live queue is set when the patient checks in, so a new booking cannot move ahead of patients already waiting.</p>}
            </div>
          </section>}
          <section className="space-y-4">
            <div className="flex items-center justify-between border-b border-ink/[0.08] pb-3">
              <span className="ds-eyebrow">Patient details</span>
              {(walkin || slotBooking) && <span className="rounded-full bg-brand-50 px-2.5 py-1 text-xs font-medium text-brand-800 ring-1 ring-brand-100">{walkin ? 'Today · walk-in' : `${selectedDateLabel} · arrival ${time}`}</span>}
            </div>
            {walkin ? <PatientIntakeFields compact value={value} requireAge intakeSchema={intakeSchema} onChange={next => { setValue(next); if (next.name !== value.name || next.phone !== value.phone) setPatientId(undefined); }} /> : <div className="grid gap-4 sm:grid-cols-2">
              <label className={labelClass}>Patient name<input aria-label="Patient name" required autoComplete="name" placeholder="Full name" value={value.name} onChange={e => { setValue({ ...value, name: e.target.value }); setPatientId(undefined); }} className={fieldClass} /></label>
              <label className={labelClass}>Phone number
                <div className={`${fieldClass} flex items-center gap-2 px-0 pl-3 pr-0 ${showPhoneError ? 'border-rose-400 focus-within:border-rose-500' : ''}`}>
                  {dialCode && !value.phone.startsWith('+') && <span aria-hidden className="select-none text-sm text-neutral-500">{dialCode}</span>}
                  <input aria-label="Contact number" aria-invalid={showPhoneError} required type="tel" inputMode="tel" autoComplete="tel" maxLength={20} placeholder="Mobile number" value={value.phone} onChange={e => { const cleaned = e.target.value.replace(/[^\d+]/g, '').replace(/(?!^)\+/g, '').slice(0, 20); setValue({ ...value, phone: cleaned }); setPatientId(undefined); if (phoneBlurred) setPhoneBlurred(false); }} onBlur={() => { if (value.phone.length > 0) setPhoneBlurred(true); }} className="h-full flex-1 border-0 bg-transparent px-2 text-sm outline-none focus:ring-0" />
                </div>
                {showPhoneError && !phoneCheck.ok && <span className="mt-1 block text-[11px] font-medium text-rose-700">{phoneCheck.error}</span>}
              </label>
            </div>}
            {matches.length > 0 && (
              <div className="ds-inset p-2.5">
                <p className="mb-2 text-[11px] font-medium text-neutral-600">Existing patient? Tap to select.</p>
                <div className="space-y-1.5">
                  {matches.slice(0, 3).map(patient => (
                    <button type="button" key={patient.id} onClick={() => {
                      const patAge = patient.dob ? calculateAgeFromDob(patient.dob) : (patient.reported_age == null ? '' : String(patient.reported_age));
                      setPatientId(patient.id);
                      setValue({ ...value, name: patient.name, phone: patient.phone, dob: patient.dob || '', age: patAge, ageUnit: patient.age_unit || 'years', gender: patient.gender?.toLowerCase() || '', bloodGroup: patient.blood_group || '', address: patient.address || '' });
                    }} className={`flex w-full items-center justify-between rounded-lg border px-3 py-2 text-left text-xs transition-colors ${patientId === patient.id ? 'border-brand-500 bg-brand-50 text-ink font-medium' : 'border-neutral-200 bg-white text-neutral-700 hover:border-brand-400'}`}>
                      <span>{patient.name} <span className="text-neutral-500">· {patient.phone}</span></span>
                      {patientId === patient.id && <Check className="h-3.5 w-3.5 text-brand-600" />}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div>
              <label className={`block ${labelClass}`} htmlFor="chief-complaint">Reason for visit {walkin ? <span className="text-rose-600">*</span> : <span className="font-normal text-neutral-500">(optional)</span>}</label>
              <div className="relative mt-1.5">
                <select
                  id="chief-complaint"
                  value={complaint}
                  onChange={event => setComplaint(event.target.value)}
                  className={`${fieldClass} mt-0 w-full appearance-none pr-9`}
                >
                  <option value="">Select a reason…</option>
                  {reasonOptions.map(opt => (
                    <option key={opt} value={opt}>{opt}</option>
                  ))}
                </select>
                <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
              </div>
              {complaint === 'Other' && (
                <input
                  autoFocus
                  value={complaintOther}
                  onChange={event => setComplaintOther(event.target.value)}
                  placeholder="Describe reason for visit"
                  maxLength={120}
                  className={`${fieldClass} mt-2`}
                />
              )}
            </div>

          </section>
          {doctorsLoading && <div role="status" className="mt-3 text-xs text-neutral-600">Loading clinic details…</div>}
          {doctorsError && <div role="alert" className="mt-3 text-xs text-rose-700">Unable to load clinic details. <button type="button" onClick={() => retryDoctors()} className="underline">Retry</button></div>}
          {!doctorsLoading && !doctorsError && !doctorId && <div role="alert" className="mt-3 text-xs text-rose-700">No active doctor is configured for this clinic.</div>}
          {error && <div role="alert" className="ds-banner ds-banner-error mt-3">{error}</div>}
          {showBlockingBanner && (
            <div role="alert" className="mt-3 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
              <p className="mb-1 font-semibold">Fix the following before booking:</p>
              <ul className="list-disc space-y-0.5 pl-4">
                {blockingIssues.map((issue, i) => <li key={i}>{issue}</li>)}
              </ul>
            </div>
          )}
        </div>
        <footer className="flex items-center justify-between gap-3 border-t border-line bg-neutral-50 px-5 py-3.5 sm:px-6">
          <button type="button" disabled={pending} onClick={() => store.setBookingModalOpen(false)} className="ds-btn ds-btn-ghost">Cancel</button>
          <button type="submit" disabled={pending} aria-disabled={!canSubmit} className={`ds-btn ds-btn-primary px-5 ${!canSubmit ? 'opacity-60' : ''}`}>{pending ? 'Saving…' : walkin ? 'Check in patient' : 'Book appointment'}<ArrowRight className="h-4 w-4" /></button>
        </footer>
      </form>
    </div>
  );
}
