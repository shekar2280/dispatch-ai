'use client';

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  DEFAULT_CLINIC_PROFILE,
  DEFAULT_WEEKLY_HOURS,
  DaySchedule,
  normalizeVoicePersona,
} from '../constants';
import { useClinicStore } from '../store';
import { httpClient } from '@/lib/api/httpClient';
import { getEmergencyNumberByCountry } from '@/lib/emergencyNumbers';
import {
  normalizeWeeklySchedule,
  serializeWeeklyScheduleToRows,
} from '@/lib/weekly-schedule';
import type { VoiceConfiguration } from './useSpeechCapabilities';

export interface ClinicServiceEntry {
  id: string;
  label: string;
  aliases: string[];
  active: boolean;
}

export type IntakeFieldRequirement = 'required' | 'optional' | 'hidden';

export interface IntakeCustomField {
  id: string;
  label: string;
  type: 'text' | 'number' | 'select' | 'date' | 'checkbox';
  options?: string[];
  required: boolean;
}

export interface IntakeSchema {
  core: {
    gender: IntakeFieldRequirement;
    dob: IntakeFieldRequirement;
    address: IntakeFieldRequirement;
    blood_group: IntakeFieldRequirement;
  };
  custom: IntakeCustomField[];
}

export const DEFAULT_INTAKE_SCHEMA: IntakeSchema = {
  core: { gender: 'optional', dob: 'optional', address: 'optional', blood_group: 'optional' },
  custom: [],
};

interface ClinicSettingsData {
  orgId: string;
  clinicName: string;
  doctorName: string;
  doctorEmail: string;
  doctorPhone: string;
  specialty: string;
  consultationFee: string;
  countryCode: string;
  currencyCode: string;
  currencySymbol: string;
  city: string;
  clinicAddress: string;
  timezone: string;
  emergencyPhone: string;
  slotDuration: string;
  slotBuffer: string;
  maxDailyPatients: string;
  patientsPerSlot: string;
  weeklyHours: Record<string, DaySchedule>;
  greetingPrompt: string;
  voicePersona: string;
  languageMode: string;
  voiceConfiguration: VoiceConfiguration;
  servicesOffered: ClinicServiceEntry[];
  intakeSchema: IntakeSchema;
}

export function mapClinicSettings(userRow: any, email = '', hoursRows: unknown = null): ClinicSettingsData {
  const targetOrgId = userRow.org_id || '';
  const defaultData: ClinicSettingsData = {
    orgId: targetOrgId,
    clinicName: DEFAULT_CLINIC_PROFILE.clinicName,
    doctorName: DEFAULT_CLINIC_PROFILE.doctorName,
    doctorEmail: DEFAULT_CLINIC_PROFILE.doctorEmail,
    doctorPhone: DEFAULT_CLINIC_PROFILE.doctorPhone,
    specialty: DEFAULT_CLINIC_PROFILE.specialty,
    consultationFee: DEFAULT_CLINIC_PROFILE.consultationFee,
    countryCode: '',
    currencyCode: '',
    currencySymbol: '',
    city: DEFAULT_CLINIC_PROFILE.city || '',
    clinicAddress: DEFAULT_CLINIC_PROFILE.clinicAddress || '',
    timezone: '',
    emergencyPhone: DEFAULT_CLINIC_PROFILE.emergencyPhone,
    slotDuration: '30',
    slotBuffer: '0',
    maxDailyPatients: '100',
    patientsPerSlot: '1',
    weeklyHours: DEFAULT_WEEKLY_HOURS,
    greetingPrompt: DEFAULT_CLINIC_PROFILE.defaultGreetingPrompt,
    voicePersona: 'priya',
    languageMode: 'en_hi_bilingual',
    voiceConfiguration: { language: 'en', greetings: {}, fallback_voice_id: null },
    servicesOffered: [],
    intakeSchema: DEFAULT_INTAKE_SCHEMA,
  };

  defaultData.doctorEmail = email;

  if (userRow?.org_id) {
    defaultData.orgId = targetOrgId;
  }
  const org = (userRow?.organizations || userRow) as any;
  if (org && typeof org === 'object') {
    const voiceSettings = org.voice_settings || {};
    if (org.name) defaultData.clinicName = org.name;
    if (org.phone) defaultData.doctorPhone = org.phone;
    if (userRow.full_name) defaultData.doctorName = userRow.full_name;
    if (org.specialty) defaultData.specialty = org.specialty;
    if (org.consultation_fee != null) defaultData.consultationFee = String(org.consultation_fee);
    if (org.country_code) defaultData.countryCode = org.country_code;
    if (org.currency_code) defaultData.currencyCode = org.currency_code;
    if (org.currency_symbol) defaultData.currencySymbol = org.currency_symbol;
    if (org.city) defaultData.city = org.city;
    if (org.address) defaultData.clinicAddress = org.address;
    if (org.timezone) defaultData.timezone = org.timezone;
    if (org.slot_minutes != null) defaultData.slotDuration = String(org.slot_minutes);
    if (org.buffer_minutes != null) defaultData.slotBuffer = String(org.buffer_minutes);
    if (org.max_daily_patients != null) defaultData.maxDailyPatients = String(org.max_daily_patients);
    if (org.patients_per_slot != null) defaultData.patientsPerSlot = String(org.patients_per_slot);
    if (org.emergency_phone) {
      defaultData.emergencyPhone = org.emergency_phone;
    } else {
      defaultData.emergencyPhone = getEmergencyNumberByCountry(defaultData.countryCode);
    }

    const resolvedClinicName = defaultData.clinicName || 'our clinic';
    defaultData.greetingPrompt = (voiceSettings.ai_greeting_prompt || defaultData.greetingPrompt)
      .replace(/\{\{?clinic_name\}?\}/gi, resolvedClinicName);
    defaultData.voicePersona = normalizeVoicePersona(voiceSettings.ai_voice_name || defaultData.voicePersona);
    defaultData.languageMode = voiceSettings.ai_language_mode || defaultData.languageMode;
    const language = defaultData.voicePersona.endsWith('-hi') ? 'hi' : 'en';
    defaultData.voiceConfiguration = voiceSettings.voice_configuration || {
      language,
      greetings: { [language]: defaultData.greetingPrompt },
      fallback_voice_id: null,
    };
    if (Array.isArray(org.services_offered)) {
      defaultData.servicesOffered = org.services_offered
        .filter((s: any) => s && typeof s === 'object' && s.id && s.label)
        .map((s: any) => ({
          id: String(s.id),
          label: String(s.label),
          aliases: Array.isArray(s.aliases) ? s.aliases.map(String) : [],
          active: s.active !== false,
        }));
    }
    if (org.intake_schema && typeof org.intake_schema === 'object') {
      const raw = org.intake_schema;
      defaultData.intakeSchema = {
        core: {
          gender: raw.core?.gender || DEFAULT_INTAKE_SCHEMA.core.gender,
          dob: raw.core?.dob || DEFAULT_INTAKE_SCHEMA.core.dob,
          address: raw.core?.address || DEFAULT_INTAKE_SCHEMA.core.address,
          blood_group: raw.core?.blood_group || DEFAULT_INTAKE_SCHEMA.core.blood_group,
        },
        custom: Array.isArray(raw.custom)
          ? raw.custom
              .filter((f: any) => f && f.id && f.label && f.type)
              .map((f: any) => ({
                id: String(f.id),
                label: String(f.label),
                type: f.type,
                options: Array.isArray(f.options) ? f.options.map(String) : undefined,
                required: Boolean(f.required),
              }))
          : [],
      };
    }
    if (defaultData.voiceConfiguration?.greetings) {
      const resolvedGreetings: Record<string, string> = {};
      for (const [lang, text] of Object.entries(defaultData.voiceConfiguration.greetings)) {
        resolvedGreetings[lang] = (text || '').replace(/\{\{?clinic_name\}?\}/gi, resolvedClinicName);
      }
      defaultData.voiceConfiguration.greetings = resolvedGreetings;
    }
    defaultData.greetingPrompt = (
      defaultData.voiceConfiguration.greetings[defaultData.voiceConfiguration.language] ||
      defaultData.greetingPrompt ||
      ''
    ).replace(/\{\{?clinic_name\}?\}/gi, resolvedClinicName);
  }

  if (Array.isArray(hoursRows) && hoursRows.length > 0) {
    defaultData.weeklyHours = normalizeWeeklySchedule(hoursRows);
  }

  return defaultData;
}

export function useClinicSettingsQuery() {
  const orgId = useClinicStore((state) => state.orgId);
  return useQuery({
    queryKey: ['clinic-settings', orgId],
    queryFn: async () => {
      const [res, hoursRows] = await Promise.all([
        httpClient.get<{ user: any; org: any }>('/api/v1/auth/me'),
        httpClient.get<Array<{ weekday: number; opens_at: string; closes_at: string }>>(
          '/api/v1/org/me/hours',
        ).catch(() => []),
      ]);
      const user = res.user;
      const org = res.org;
      return mapClinicSettings({ ...user, organizations: org }, user?.email || '', hoursRows);
    },
    enabled: Boolean(orgId),
  });
}

interface SaveClinicPayload {
  orgId: string;
  countryName: string;
  data: ClinicSettingsData;
}

async function saveClinicSettings(payload: SaveClinicPayload): Promise<void> {
  const { orgId, countryName, data } = payload;
  if (!data.countryCode || !countryName || !data.currencyCode || !data.timezone) {
    throw new Error('Country, currency, and timezone are required.');
  }
  const slotDuration = Number(data.slotDuration);
  const slotBuffer = Number(data.slotBuffer);
  const maxDailyPatients = Number(data.maxDailyPatients);
  const patientsPerSlot = Number(data.patientsPerSlot);
  if (
    !Number.isInteger(slotDuration) ||
    slotDuration <= 0 ||
    !Number.isInteger(slotBuffer) ||
    slotBuffer < 0 ||
    !Number.isInteger(maxDailyPatients) ||
    maxDailyPatients <= 0 ||
    !Number.isInteger(patientsPerSlot) ||
    patientsPerSlot <= 0
  ) {
    throw new Error('Valid slot duration, buffer, patients per slot, and daily capacity are required.');
  }

  const hourRows = serializeWeeklyScheduleToRows(data.weeklyHours);
  await httpClient.put('/api/v1/org/me/hours', { hours: hourRows }, { orgId });

  if (data.doctorName.trim()) {
    await httpClient.patch('/api/v1/auth/me', { full_name: data.doctorName.trim() }, { orgId });
  }

  await httpClient.patch('/api/v1/org/me', {
    specialty: data.specialty.trim() || null,
    services_offered: data.servicesOffered,
    intake_schema: data.intakeSchema,
    name: data.clinicName,
    country_code: data.countryCode,
    currency_code: data.currencyCode,
    city: data.city,
    address: data.clinicAddress,
    timezone: data.timezone,
    phone: data.doctorPhone,
    slot_minutes: slotDuration,
    buffer_minutes: slotBuffer,
    max_daily_patients: maxDailyPatients,
    patients_per_slot: patientsPerSlot,
    consultation_fee: data.consultationFee ? parseFloat(data.consultationFee) : 0,
    emergency_phone: data.emergencyPhone,
    voice_settings: {
      ai_greeting_prompt: data.greetingPrompt,
      ai_voice_name: data.voicePersona,
      ai_language_mode: data.languageMode,
      voice_configuration: {
        ...data.voiceConfiguration,
        greetings: {
          ...data.voiceConfiguration.greetings,
          [data.voiceConfiguration.language]: data.greetingPrompt,
        },
      },
    },
  }, { orgId });
}

export function useSaveClinicSettingsMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: saveClinicSettings,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['clinic-settings'] });
      queryClient.invalidateQueries({ queryKey: ['clinic-organization'] });
      queryClient.invalidateQueries({ queryKey: ['clinic', 'billing-catalog'] });
    },
  });
}
