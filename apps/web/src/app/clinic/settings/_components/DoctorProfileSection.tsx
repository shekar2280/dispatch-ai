'use client';

import React, { useState, useEffect } from 'react';
import {
  Building2, Mail, Phone, MapPin,
  ShieldAlert, AlertTriangle, Trash2, X, Loader2, CheckCircle2,
  Globe, Clock, ChevronDown,
} from 'lucide-react';
import { useClinicSettings } from '../../_context/ClinicSettingsContext';
import { ALL_COUNTRIES, getTimezoneGroupsForCountry } from '@/lib/country-metadata';
import {
  CLINIC_NAME_MAX,
  PERSON_NAME_MAX,
  personNameError,
  sanitizePersonName,
  clinicNameError,
  emergencyPhoneError,
  phoneError,
  phonePlaceholder,
  sanitizeClinicName,
  sanitizeEmergencyPhone,
  sanitizeNationalPhone,
} from '@/lib/profile-validation';

function Field({ label, icon: Icon, children, span, error, hint }: { label: string; icon?: React.ElementType; children: React.ReactNode; span?: string; error?: string | null; hint?: string }) {
  return (
    <div className={`space-y-1 ${span ?? ''}`}>
      <label className="flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wide text-neutral-500">
        {Icon && <Icon className="h-3 w-3 text-neutral-400" strokeWidth={2} />}
        {label}
      </label>
      {children}
      {error ? (
        <p role="alert" className="text-[11px] font-medium text-rose-600">{error}</p>
      ) : hint ? (
        <p className="text-[11px] text-neutral-400">{hint}</p>
      ) : null}
    </div>
  );
}

function GroupLabel({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-2 text-[10.5px] font-semibold uppercase tracking-wider text-neutral-400">
      <span className="h-px w-3 bg-neutral-200" />
      {children}
      <span className="h-px flex-1 bg-neutral-200" />
    </div>
  );
}

export function DoctorProfileSection() {
  const {
    clinicName, setClinicName,
    doctorName, setDoctorName,
    specialty, setSpecialty,
    countryCode,
    countryProfile,
    handleCountryChange,
    emergencyPhone, setEmergencyPhone,
    doctorEmail,
    doctorPhone, setDoctorPhone,
    city, setCity,
    clinicAddress, setClinicAddress,
    timezone, setTimezone,
    deleteModalOpen, setDeleteModalOpen,
    isDeletingAccount, deletionResult, handleDeleteAccount,
  } = useClinicSettings();

  const [confirmClinicName, setConfirmClinicName] = useState('');
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const touch = (key: string) => setTouched((t) => (t[key] ? t : { ...t, [key]: true }));
  const [localTimeDisplay, setLocalTimeDisplay] = useState('');
  const timezoneGroups = React.useMemo(
    () => getTimezoneGroupsForCountry(countryCode, countryProfile.name),
    [countryCode, countryProfile.name]
  );

  useEffect(() => {
    const updateTime = () => {
      if (!timezone) {
        setLocalTimeDisplay('Select timezone');
        return;
      }
      try {
        const now = new Date();
        const formatted = new Intl.DateTimeFormat('en-US', {
          timeZone: timezone || undefined,
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
          hour12: true,
          timeZoneName: 'shortOffset',
        }).format(now);
        setLocalTimeDisplay(formatted);
      } catch {
        setLocalTimeDisplay(timezone || 'Select timezone');
      }
    };
    updateTime();
    const timer = setInterval(updateTime, 1000);
    return () => clearInterval(timer);
  }, [timezone]);

  const isDeleteConfirmed = confirmClinicName.trim() === clinicName.trim();

  const nationalPhone = React.useMemo(() => {
    const raw = (doctorPhone || '').trim();
    if (!raw) return '';
    const code = countryProfile.phoneCode || '';
    const stripped = code && raw.startsWith(code) ? raw.slice(code.length) : raw;
    return stripped.replace(/^[\s+-]+/, '');
  }, [doctorPhone, countryProfile.phoneCode]);

  const clinicNameErr = touched.clinicName ? clinicNameError(clinicName) : null;
  const doctorNameErr = touched.doctorName ? personNameError(doctorName) : null;
  const phoneErr = touched.phone ? phoneError(nationalPhone, countryCode) : null;
  const emergencyErr = touched.emergency ? emergencyPhoneError(emergencyPhone) : null;
  const phoneExample = phonePlaceholder(countryCode);

  return (
    <div className="space-y-3 animate-fade-in">
      <div className="bg-white border border-line rounded-2xl shadow-card overflow-hidden">
        <div className="p-4 sm:p-5 space-y-4">
          <div className="space-y-2.5">
            <GroupLabel>Clinic & doctor</GroupLabel>
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-x-4 gap-y-3">
              <Field label="Clinic name" icon={Building2} span="sm:col-span-6" error={clinicNameErr}>
                <input
                  type="text"
                  value={clinicName}
                  onChange={(e) => setClinicName(sanitizeClinicName(e.target.value))}
                  onBlur={() => touch('clinicName')}
                  maxLength={CLINIC_NAME_MAX}
                  aria-invalid={Boolean(clinicNameErr)}
                  placeholder="e.g. City Care & Wellness Clinic"
                  className={`ds-input h-9 ${clinicNameErr ? '!border-rose-400' : ''}`}
                />
              </Field>
              <Field label="Doctor name" span="sm:col-span-6" error={doctorNameErr}>
                <input
                  type="text"
                  value={doctorName}
                  onChange={(e) => setDoctorName(sanitizePersonName(e.target.value))}
                  onBlur={() => touch('doctorName')}
                  maxLength={PERSON_NAME_MAX}
                  aria-invalid={Boolean(doctorNameErr)}
                  placeholder="e.g. Dr. Priya Patel"
                  className="ds-input h-9"
                />
              </Field>
              <Field label="Email" icon={Mail} span="sm:col-span-6" hint="Sign-in email. It can't be changed here.">
                <input
                  type="email"
                  value={doctorEmail}
                  readOnly
                  aria-readonly="true"
                  className="ds-input h-9 cursor-default bg-neutral-50 text-neutral-500"
                />
              </Field>
              <Field label="Doctor phone" icon={Phone} span="sm:col-span-6" error={phoneErr}>
                <div className={`flex rounded-lg border ${phoneErr ? 'border-rose-400' : 'border-neutral-200'} bg-white shadow-2xs focus-within:border-ink/40 focus-within:ring-2 focus-within:ring-ink/10 transition-all overflow-hidden h-9`}>
                  <div className="relative shrink-0 border-r border-neutral-200 bg-neutral-50/80 flex items-center">
                    <select
                      value={countryCode}
                      onChange={(e) => handleCountryChange(e.target.value)}
                      className="h-full pl-2.5 pr-7 text-xs font-semibold text-neutral-800 bg-transparent outline-none cursor-pointer appearance-none"
                      title={`Region: ${countryProfile.name} (${countryProfile.phoneCode})`}
                    >
                      <option value="">Select</option>
                      {ALL_COUNTRIES.map((c) => (
                        <option key={c.code} value={c.code}>
                          {c.code} ({c.phoneCode})
                        </option>
                      ))}
                    </select>
                    <ChevronDown aria-hidden className="pointer-events-none absolute right-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
                  </div>
                  <input
                    type="tel"
                    value={nationalPhone}
                    onChange={(e) => {
                      const national = sanitizeNationalPhone(e.target.value, countryCode);
                      const prefix = countryProfile.phoneCode ? `${countryProfile.phoneCode} ` : '';
                      setDoctorPhone(national ? `${prefix}${national}` : '');
                    }}
                    onBlur={() => touch('phone')}
                    aria-invalid={Boolean(phoneErr)}
                    placeholder={phoneExample || 'Phone number'}
                    inputMode="numeric"
                    className="w-full px-2.5 text-xs bg-transparent font-medium text-neutral-900 outline-none font-mono"
                  />
                </div>
              </Field>
            </div>
          </div>

          <div className="h-px bg-neutral-100" />

          <div className="space-y-2.5">
            <GroupLabel>Location & timezone</GroupLabel>
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-x-4 gap-y-3">
              <Field label="City" icon={MapPin} span="sm:col-span-4">
                <input
                  type="text"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  placeholder="e.g. Mumbai"
                  className="ds-input h-9"
                />
              </Field>
              <Field label="Street address" span="sm:col-span-8">
                <input
                  type="text"
                  value={clinicAddress}
                  onChange={(e) => setClinicAddress(e.target.value)}
                  placeholder="Suite 101, Medical Enclave, Main Road, Landmark"
                  className="ds-input h-9"
                />
              </Field>
              <Field label="Practice timezone" icon={Globe} span="sm:col-span-8">
                <div className="relative">
                  <select
                    value={timezone}
                    onChange={(e) => setTimezone(e.target.value)}
                    className="w-full h-9 pl-3 pr-9 text-xs bg-white border border-neutral-200 rounded-lg font-medium text-neutral-900 outline-none focus:border-ink/40 focus:ring-2 focus:ring-ink/10 transition-all shadow-2xs cursor-pointer appearance-none"
                  >
                    {!timezoneGroups.some((g) => g.options.some((o) => o.value === timezone)) && (
                      <option value={timezone}>{timezone || 'Select timezone'}</option>
                    )}
                    {timezoneGroups.map((group) => (
                      <optgroup key={group.region} label={group.region}>
                        {group.options.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </optgroup>
                    ))}
                  </select>
                  <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400" />
                </div>
              </Field>
              <Field label="Clinic local time" icon={Clock} span="sm:col-span-4">
                <div className="h-9 px-3 rounded-lg bg-neutral-50 border border-neutral-200/80 flex items-center justify-center">
                  <span className="font-mono text-xs font-semibold text-neutral-900 tabular-nums tracking-tight">
                    {localTimeDisplay}
                  </span>
                </div>
              </Field>
            </div>
          </div>

          <div className="h-px bg-neutral-100" />

          <div className="space-y-2.5">
            <GroupLabel>Emergency</GroupLabel>
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-x-4 gap-y-2 items-center">
              <div className="sm:col-span-8 flex items-start gap-2.5">
                <div className="w-7 h-7 rounded-lg bg-rose-50 border border-rose-200 text-rose-600 flex items-center justify-center shrink-0 mt-0.5">
                  <ShieldAlert className="w-3.5 h-3.5" />
                </div>
                <p className="text-[11.5px] text-neutral-600 leading-snug">
                  <span className="font-semibold text-neutral-900">Emergency hotline.</span>{' '}
                  Receptionist directs medical emergencies to this number — confirm it matches your local service.
                </p>
              </div>
              <Field label="Hotline number" span="sm:col-span-4" error={emergencyErr}>
                <div className="relative">
                  <Phone className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-rose-500" />
                  <input
                    type="text"
                    value={emergencyPhone}
                    onChange={(e) => setEmergencyPhone(sanitizeEmergencyPhone(e.target.value))}
                    onBlur={() => touch('emergency')}
                    inputMode="tel"
                    aria-invalid={Boolean(emergencyErr)}
                    placeholder="e.g. 102"
                    className="w-full h-9 pl-8 pr-3 text-xs bg-white border border-rose-300 rounded-lg font-mono font-semibold text-rose-950 outline-none focus:border-rose-600 focus:ring-2 focus:ring-rose-600/15 shadow-2xs"
                  />
                </div>
              </Field>
            </div>
          </div>
        </div>

        <div className="border-t border-neutral-100 bg-neutral-50/60 px-4 sm:px-5 py-2.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            <div className="w-6 h-6 rounded-md bg-rose-50 border border-rose-200 text-rose-600 flex items-center justify-center shrink-0">
              <AlertTriangle className="w-3 h-3" />
            </div>
            <p className="text-[11.5px] text-neutral-600 truncate">
              <span className="font-semibold text-rose-900">Delete clinic account.</span>{' '}
              <span className="hidden sm:inline">Permanently removes this clinic after a 14-day grace window.</span>
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              setConfirmClinicName('');
              setDeleteModalOpen(true);
            }}
            className="inline-flex items-center gap-1.5 px-3 h-8 rounded-lg text-[11.5px] font-semibold text-rose-700 bg-white border border-rose-300 hover:bg-rose-50 hover:border-rose-400 transition-all shadow-2xs active:scale-[0.98] shrink-0"
          >
            <Trash2 className="w-3 h-3" />
            <span>Delete account</span>
          </button>
        </div>
      </div>

      {deleteModalOpen && (
        <div className="fixed inset-0 z-50 bg-ink/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white border border-neutral-200 rounded-2xl p-5 max-w-md w-full shadow-pop space-y-4 animate-scale-in">
            {deletionResult ? (
              <>
                <div className="flex items-start justify-between gap-3">
                  <div className="w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-600 flex items-center justify-center shrink-0 animate-scale-in">
                    <CheckCircle2 className="w-5 h-5" />
                  </div>
                </div>
                <div className="space-y-1.5">
                  <h4 className="text-base font-semibold text-neutral-950">Deletion scheduled</h4>
                  <p className="text-xs text-neutral-500 leading-relaxed">
                    Your clinic will be permanently deleted on{' '}
                    <span className="font-semibold text-neutral-900">
                      {new Date(deletionResult.scheduled_purge_at).toLocaleDateString(undefined, {
                        year: 'numeric', month: 'long', day: 'numeric',
                      })}
                    </span>
                    . Sign in any time before then to restore it. Signing you out now…
                  </p>
                </div>
                <div className="flex items-center justify-center pt-2">
                  <Loader2 className="w-4 h-4 animate-spin text-neutral-400" />
                </div>
              </>
            ) : (
              <>
                <div className="flex items-start justify-between gap-3">
                  <div className="w-9 h-9 rounded-xl bg-rose-50 border border-rose-200 text-rose-600 flex items-center justify-center shrink-0">
                    <AlertTriangle className="w-5 h-5" />
                  </div>
                  <button
                    type="button"
                    onClick={() => !isDeletingAccount && setDeleteModalOpen(false)}
                    disabled={isDeletingAccount}
                    className="w-7 h-7 rounded-lg text-neutral-400 hover:text-neutral-700 hover:bg-neutral-100 flex items-center justify-center cursor-pointer transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <div className="space-y-1.5">
                  <h4 className="text-base font-semibold text-neutral-950">Delete clinic account</h4>
                  <p className="text-xs text-neutral-500 leading-relaxed">
                    This schedules <span className="font-semibold text-neutral-900">{clinicName}</span> for permanent deletion in 14 days. You can sign in during that window and restore everything with one click.
                  </p>
                </div>

                <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3 space-y-2">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-600">What happens</p>
                  <ul className="space-y-1 text-xs text-neutral-700">
                    <li className="flex gap-2"><span className="text-rose-500">•</span> Call audio recordings are deleted <span className="font-semibold">immediately</span>.</li>
                    <li className="flex gap-2"><span className="text-neutral-400">•</span> Patient records, appointments, call transcripts, and billing are kept for 14 days.</li>
                    <li className="flex gap-2"><span className="text-neutral-400">•</span> Staff members lose access right away.</li>
                    <li className="flex gap-2"><span className="text-neutral-400">•</span> After 14 days everything is permanently deleted and the email can be reused.</li>
                  </ul>
                </div>

                <div className="space-y-1.5 pt-1">
                  <label className="text-xs font-medium text-neutral-700 block">
                    Type <span className="font-semibold text-neutral-950 select-all">{clinicName}</span> to confirm
                  </label>
                  <input
                    type="text"
                    value={confirmClinicName}
                    onChange={(e) => setConfirmClinicName(e.target.value)}
                    placeholder={clinicName}
                    disabled={isDeletingAccount}
                    className="w-full h-9 px-3 text-xs bg-white border border-neutral-200 rounded-lg font-medium text-neutral-900 outline-none focus:border-rose-600 focus:ring-1 focus:ring-rose-600/20 transition-all shadow-2xs disabled:opacity-60"
                  />
                </div>

                <div className="flex items-center justify-end gap-2 pt-2 border-t border-neutral-100">
                  <button
                    type="button"
                    onClick={() => setDeleteModalOpen(false)}
                    disabled={isDeletingAccount}
                    className="px-3.5 py-1.5 rounded-lg text-xs font-medium text-neutral-600 hover:bg-neutral-100 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    Cancel
                  </button>

                  <button
                    type="button"
                    disabled={!isDeleteConfirmed || isDeletingAccount}
                    onClick={handleDeleteAccount}
                    className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all duration-150 ${isDeleteConfirmed && !isDeletingAccount
                        ? 'bg-rose-600 text-white hover:bg-rose-700 shadow-xs cursor-pointer active:scale-[0.98]'
                        : 'bg-rose-200 text-rose-400 cursor-not-allowed'
                      }`}
                  >
                    {isDeletingAccount ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        <span>Scheduling deletion…</span>
                      </>
                    ) : (
                      <>
                        <Trash2 className="w-3.5 h-3.5" />
                        <span>Schedule deletion</span>
                      </>
                    )}
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
