import React, { useEffect, useMemo, useRef, useState } from 'react';
import { CalendarDays, ChevronDown, X } from 'lucide-react';
import { ClinicCalendarPopover } from './ClinicCalendarPopover';
import { hasPlausiblePhoneDigits } from './chiefComplaints';
import { formatDateISO } from '../utils';
import { DEFAULT_INTAKE_SCHEMA, type IntakeCustomField, type IntakeSchema } from '../_hooks/useClinicQuery';

export type CustomFieldValues = Record<string, string | number | boolean>;

export interface IntakeValues {
  name: string;
  phone: string;
  dob: string;
  age: string;
  ageUnit: 'years' | 'months';
  gender?: string;
  bloodGroup?: string;
  address?: string;
  customFields?: CustomFieldValues;
}

export function calculateAgeFromDob(dobStr: string): string {
  if (!dobStr) return '';
  const [y, m, d] = dobStr.split('-').map(Number);
  if (!y || !m || !d) return '';
  const birthDate = new Date(y, m - 1, d);
  if (isNaN(birthDate.getTime())) return '';
  const today = new Date();
  let age = today.getFullYear() - birthDate.getFullYear();
  const monthDiff = today.getMonth() - birthDate.getMonth();
  if (monthDiff < 0 || (monthDiff === 0 && today.getDate() < birthDate.getDate())) {
    age--;
  }
  return age >= 0 ? String(age) : '';
}

function formatDobLabel(dob: string): string {
  if (!dob) return '';
  const [y, m, d] = dob.split('-').map(Number);
  if (!y || !m || !d) return dob;
  const date = new Date(y, m - 1, d);
  if (isNaN(date.getTime())) return dob;
  return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

function isCustomFieldFilled(field: IntakeCustomField, raw: unknown): boolean {
  if (field.type === 'checkbox') return raw === true;
  if (raw === undefined || raw === null) return false;
  return String(raw).trim().length > 0;
}

export function validIntake(
  value: IntakeValues,
  requireAge = true,
  intakeSchema: IntakeSchema = DEFAULT_INTAKE_SCHEMA,
) {
  const core = intakeSchema.core;
  const age = Number(value.age);
  const ageValid = value.age.trim() !== '' && Number.isInteger(age) && age >= 0 && age <= 130;
  const dobValid = core.dob !== 'required' || Boolean(value.dob && value.dob.trim());
  const genderValid = core.gender !== 'required' || Boolean(value.gender && value.gender.trim());
  const bloodGroupValid = core.blood_group !== 'required' || Boolean(value.bloodGroup && value.bloodGroup.trim());
  const addressValid = core.address !== 'required' || Boolean(value.address && value.address.trim());
  const customValid = (intakeSchema.custom || []).every(
    f => !f.required || isCustomFieldFilled(f, value.customFields?.[f.id]),
  );
  return Boolean(
    value.name.trim() &&
    hasPlausiblePhoneDigits(value.phone) &&
    (!requireAge || value.dob || ageValid) &&
    dobValid &&
    genderValid &&
    bloodGroupValid &&
    addressValid &&
    customValid
  );
}

interface PatientIntakeFieldsProps {
  value: IntakeValues;
  onChange: (value: IntakeValues) => void;
  requireAge?: boolean;
  compact?: boolean;
  intakeSchema?: IntakeSchema;
}

const inputClass = 'ds-input mt-1.5 h-10 rounded-xl read-only:bg-neutral-100 read-only:text-neutral-500';
const labelClass = 'text-xs font-semibold text-neutral-700';

export default function PatientIntakeFields({
  value,
  onChange,
  requireAge = true,
  compact = false,
  intakeSchema = DEFAULT_INTAKE_SCHEMA,
}: PatientIntakeFieldsProps) {
  const core = intakeSchema.core;
  const customFields = intakeSchema.custom || [];
  const genderRule = core.gender;
  const showDob = core.dob !== 'hidden';
  const hasOptionalBlock = genderRule === 'optional' || core.blood_group === 'optional' || core.address === 'optional';
  const setCustomField = (id: string, val: string | number | boolean) => {
    onChange({ ...value, customFields: { ...(value.customFields || {}), [id]: val } });
  };
  const [calendarOpen, setCalendarOpen] = useState(false);
  const buttonRef = useRef<HTMLDivElement>(null);
  const todayStr = useMemo(() => formatDateISO(new Date()), []);
  const field = compact ? inputClass.replace('rounded-xl', 'rounded-lg') : inputClass;

  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    if (value.dob && !value.age) {
      const calculated = calculateAgeFromDob(value.dob);
      if (calculated) {
        onChangeRef.current({ ...value, age: calculated, ageUnit: 'years' });
      }
    }
  }, [value.dob, value.age, value]);

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <label className={labelClass}>
        Patient name <span className="text-rose-600">*</span>
        <input aria-label="Patient name" required autoComplete="name" className={field} placeholder="Full name" value={value.name} onChange={event => onChange({ ...value, name: event.target.value })} />
      </label>
      <label className={labelClass}>
        Patient or guardian phone <span className="text-rose-600">*</span>
        <input aria-label="Contact number" type="tel" required autoComplete="tel" className={field} placeholder="Mobile number" value={value.phone} onChange={event => onChange({ ...value, phone: event.target.value })} />
      </label>
      {showDob && (
        <div className={`relative ${compact ? 'col-span-full' : ''}`}>
          <label className={labelClass}>
            Date of birth {core.dob === 'required' && <span className="text-rose-600">*</span>}
          </label>
          <div className="relative mt-1.5">
            <div
              ref={buttonRef}
              onClick={() => setCalendarOpen(prev => !prev)}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  setCalendarOpen(prev => !prev);
                }
              }}
              aria-label={`Date of birth: ${value.dob ? formatDobLabel(value.dob) : 'Select date'}`}
              aria-expanded={calendarOpen}
              className={`${field.replace('mt-1.5 ', '')} flex items-center justify-between text-left cursor-pointer select-none`}
            >
              <span className={value.dob ? 'text-ink font-normal' : 'text-neutral-500 font-normal'}>
                {value.dob ? formatDobLabel(value.dob) : 'Select date of birth'}
              </span>
              <div className="flex items-center gap-1 shrink-0 ml-2">
                {value.dob && (
                  <button
                    type="button"
                    aria-label="Clear date of birth"
                    onClick={(e) => {
                      e.stopPropagation();
                      onChangeRef.current({ ...value, dob: '', age: '', ageUnit: 'years' });
                    }}
                    className="rounded-md p-1 text-neutral-500 hover:bg-wash hover:text-ink transition-colors cursor-pointer"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
                <CalendarDays className="h-4 w-4 text-neutral-500 shrink-0" />
              </div>
            </div>
          </div>
          {calendarOpen && (
            <ClinicCalendarPopover
              anchorRef={buttonRef}
              selectedDate={value.dob || null}
              maxDate={todayStr}
              onSelectDate={(date) => {
                const calculated = calculateAgeFromDob(date);
                onChange({ ...value, dob: date, age: calculated, ageUnit: 'years' });
                setCalendarOpen(false);
              }}
              onClose={() => setCalendarOpen(false)}
              align="left"
            />
          )}
        </div>
      )}
      <div className={compact ? 'col-span-full' : ''}>
        <label className={labelClass} htmlFor="patient-reported-age">
          Age {requireAge && !value.dob && <span className="text-rose-600">*</span>}
          {value.dob && <span className="ml-1 text-[11px] font-normal text-neutral-500">(calculated)</span>}
        </label>
        <input
          id="patient-reported-age"
          aria-label="Age"
          type="number"
          min="0"
          max="130"
          step="1"
          className={field}
          placeholder={value.dob ? 'Calculated from DOB' : 'Age in years'}
          value={value.age}
          readOnly={Boolean(value.dob)}
          onChange={event => onChange({ ...value, age: event.target.value, ageUnit: 'years' })}
        />
      </div>
      {genderRule === 'required' && (
        <label className={labelClass}>
          Gender <span className="text-rose-600">*</span>
          <div className="relative mt-1.5">
            <select aria-label="Gender" required className={`${field} mt-0 w-full appearance-none pr-9`} value={value.gender || ''} onChange={event => onChange({ ...value, gender: event.target.value })}>
              <option value="">Select…</option>
              <option value="male">Male</option>
              <option value="female">Female</option>
              <option value="other">Other</option>
            </select>
            <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
          </div>
        </label>
      )}
      {core.blood_group === 'required' && (
        <label className={labelClass}>
          Blood group <span className="text-rose-600">*</span>
          <div className="relative mt-1.5">
            <select aria-label="Blood group" required className={`${field} mt-0 w-full appearance-none pr-9`} value={value.bloodGroup || ''} onChange={event => onChange({ ...value, bloodGroup: event.target.value })}>
              <option value="">Select…</option>
              {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map(group => <option key={group} value={group}>{group}</option>)}
            </select>
            <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
          </div>
        </label>
      )}
      {core.address === 'required' && (
        <label className={`${labelClass} col-span-full`}>
          Address <span className="text-rose-600">*</span>
          <textarea aria-label="Address" required autoComplete="street-address" maxLength={500} rows={2} className={`${field} h-auto py-2.5`} placeholder="Street, area, city" value={value.address || ''} onChange={event => onChange({ ...value, address: event.target.value })} />
        </label>
      )}
      {customFields.length > 0 && (
        <div className="col-span-full grid grid-cols-1 gap-3 sm:grid-cols-2">
          {customFields.map(cf => {
            const rawVal = value.customFields?.[cf.id];
            if (cf.type === 'checkbox') {
              return (
                <label key={cf.id} className="col-span-full flex items-center gap-2.5 rounded-xl border border-neutral-200 bg-neutral-50/70 px-3 py-2.5 text-xs font-semibold text-neutral-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={rawVal === true}
                    required={cf.required}
                    onChange={e => setCustomField(cf.id, e.target.checked)}
                    className="h-4 w-4 rounded border-neutral-300 text-brand-600 focus:ring-brand-500"
                  />
                  <span>{cf.label}{cf.required && <span className="ml-0.5 text-rose-600">*</span>}</span>
                </label>
              );
            }
            if (cf.type === 'select') {
              return (
                <label key={cf.id} className={labelClass}>
                  {cf.label}{cf.required && <span className="ml-0.5 text-rose-600">*</span>}
                  <div className="relative mt-1.5">
                    <select
                      aria-label={cf.label}
                      required={cf.required}
                      value={rawVal == null ? '' : String(rawVal)}
                      onChange={e => setCustomField(cf.id, e.target.value)}
                      className={`${field} mt-0 w-full appearance-none pr-9`}
                    >
                      <option value="">Select…</option>
                      {(cf.options || []).map(opt => (
                        <option key={opt} value={opt}>{opt}</option>
                      ))}
                    </select>
                    <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
                  </div>
                </label>
              );
            }
            return (
              <label key={cf.id} className={labelClass}>
                {cf.label}{cf.required && <span className="ml-0.5 text-rose-600">*</span>}
                <input
                  aria-label={cf.label}
                  type={cf.type === 'number' ? 'number' : cf.type === 'date' ? 'date' : 'text'}
                  required={cf.required}
                  value={rawVal == null ? '' : String(rawVal)}
                  onChange={e => setCustomField(cf.id, cf.type === 'number' && e.target.value !== '' ? Number(e.target.value) : e.target.value)}
                  className={field}
                />
              </label>
            );
          })}
        </div>
      )}
      {hasOptionalBlock && (
        <details className="ds-inset col-span-full px-3.5 py-3">
          <summary className="cursor-pointer rounded text-[13px] font-semibold text-ink">More patient details <span className="font-normal text-neutral-500">(optional)</span></summary>
          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
            {genderRule === 'optional' && (
              <label className={labelClass}>
                Gender
                <div className="relative mt-1.5">
                  <select aria-label="Gender" className={`${field} mt-0 w-full appearance-none pr-9`} value={value.gender || ''} onChange={event => onChange({ ...value, gender: event.target.value })}>
                    <option value="">Not recorded</option>
                    <option value="male">Male</option>
                    <option value="female">Female</option>
                    <option value="other">Other</option>
                  </select>
                  <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
                </div>
              </label>
            )}
            {core.blood_group === 'optional' && (
              <label className={labelClass}>
                Blood group
                <div className="relative mt-1.5">
                  <select aria-label="Blood group" className={`${field} mt-0 w-full appearance-none pr-9`} value={value.bloodGroup || ''} onChange={event => onChange({ ...value, bloodGroup: event.target.value })}>
                    <option value="">Unknown</option>
                    {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map(group => <option key={group} value={group}>{group}</option>)}
                  </select>
                  <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
                </div>
              </label>
            )}
            {core.address === 'optional' && (
              <label className={`${labelClass} sm:col-span-2`}>Address<textarea aria-label="Address" autoComplete="street-address" maxLength={500} rows={2} className={`${field} h-auto py-2.5`} placeholder="Street, area, city" value={value.address || ''} onChange={event => onChange({ ...value, address: event.target.value })} /></label>
            )}
          </div>
        </details>
      )}
    </div>
  );
}
