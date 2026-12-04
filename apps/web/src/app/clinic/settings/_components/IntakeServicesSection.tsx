'use client';

import React, { useMemo, useState } from 'react';
import { Plus, Trash2, Sparkles, ChevronDown, GripVertical } from 'lucide-react';
import { useClinicSettings } from '../../_context/ClinicSettingsContext';
import {
  DEFAULT_INTAKE_SCHEMA,
  type ClinicServiceEntry,
  type IntakeCustomField,
  type IntakeFieldRequirement,
  type IntakeSchema,
} from '../../_hooks/useClinicQuery';
import { getServicePresetsForSpecialty } from '@/lib/clinic-services-presets';

const REQUIREMENT_OPTIONS: Array<{ value: IntakeFieldRequirement; label: string; desc: string }> = [
  { value: 'required', label: 'Required', desc: 'Must be filled before booking or check-in.' },
  { value: 'optional', label: 'Optional', desc: 'Shown but not enforced.' },
  { value: 'hidden', label: 'Hidden', desc: 'Not shown at all.' },
];

const CORE_FIELD_LABELS: Record<keyof IntakeSchema['core'], string> = {
  gender: 'Gender',
  dob: 'Date of birth',
  address: 'Address',
  blood_group: 'Blood group',
};

const CUSTOM_FIELD_TYPES: Array<{ value: IntakeCustomField['type']; label: string }> = [
  { value: 'text', label: 'Short text' },
  { value: 'number', label: 'Number' },
  { value: 'select', label: 'Dropdown' },
  { value: 'date', label: 'Date' },
  { value: 'checkbox', label: 'Yes / No' },
];

function slugify(label: string): string {
  const base = label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  return base || `field_${Date.now().toString(36)}`;
}

function uniqueId(base: string, used: Set<string>): string {
  let candidate = base;
  let n = 1;
  while (used.has(candidate)) {
    candidate = `${base}_${++n}`;
  }
  return candidate;
}

export function IntakeServicesSection() {
  const {
    specialty,
    servicesOffered,
    setServicesOffered,
    intakeSchema,
    setIntakeSchema,
  } = useClinicSettings();

  const [expandedService, setExpandedService] = useState<string | null>(null);

  const usedServiceIds = useMemo(() => new Set(servicesOffered.map(s => s.id)), [servicesOffered]);
  const presetSuggestions = useMemo(() => {
    const presets = getServicePresetsForSpecialty(specialty);
    return presets.filter(p => !usedServiceIds.has(p.id));
  }, [specialty, usedServiceIds]);

  const addPreset = (preset: { id: string; label: string; aliases: string[] }) => {
    setServicesOffered([
      ...servicesOffered,
      { id: preset.id, label: preset.label, aliases: preset.aliases, active: true },
    ]);
  };

  const addAllPresets = () => {
    const additions: ClinicServiceEntry[] = presetSuggestions.map(p => ({
      id: p.id,
      label: p.label,
      aliases: p.aliases,
      active: true,
    }));
    setServicesOffered([...servicesOffered, ...additions]);
  };

  const addBlankService = () => {
    const id = uniqueId('service', usedServiceIds);
    const next: ClinicServiceEntry = { id, label: '', aliases: [], active: true };
    setServicesOffered([...servicesOffered, next]);
    setExpandedService(id);
  };

  const updateService = (id: string, patch: Partial<ClinicServiceEntry>) => {
    setServicesOffered(servicesOffered.map(s => (s.id === id ? { ...s, ...patch } : s)));
  };

  const removeService = (id: string) => {
    setServicesOffered(servicesOffered.filter(s => s.id !== id));
    if (expandedService === id) setExpandedService(null);
  };

  const updateCore = (field: keyof IntakeSchema['core'], value: IntakeFieldRequirement) => {
    setIntakeSchema({
      ...intakeSchema,
      core: { ...intakeSchema.core, [field]: value },
    });
  };

  const addCustomField = () => {
    const usedIds = new Set(intakeSchema.custom.map(f => f.id));
    const id = uniqueId('custom', usedIds);
    setIntakeSchema({
      ...intakeSchema,
      custom: [
        ...intakeSchema.custom,
        { id, label: '', type: 'text', required: false },
      ],
    });
  };

  const updateCustomField = (id: string, patch: Partial<IntakeCustomField>) => {
    setIntakeSchema({
      ...intakeSchema,
      custom: intakeSchema.custom.map(f => (f.id === id ? { ...f, ...patch } : f)),
    });
  };

  const removeCustomField = (id: string) => {
    setIntakeSchema({
      ...intakeSchema,
      custom: intakeSchema.custom.filter(f => f.id !== id),
    });
  };

  const resetIntakeDefaults = () => {
    setIntakeSchema(DEFAULT_INTAKE_SCHEMA);
  };

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-2xs">
        <header className="mb-3 flex items-start justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-ink">Reasons this clinic treats</h2>
            <p className="mt-0.5 text-xs text-neutral-500">
              The voice agent uses this list to decide whether to book a visit. Receptionists pick from it
              at check-in. Add the common things callers describe, and the words they use (aliases) so the
              AI matches &quot;my son has fever&quot; to &quot;Fever&quot;.
            </p>
          </div>
          <button type="button" onClick={addBlankService} className="ds-btn ds-btn-secondary h-9 shrink-0 gap-1.5 text-xs">
            <Plus className="h-3.5 w-3.5" /> Add reason
          </button>
        </header>

        {servicesOffered.length === 0 && (
          <div className="rounded-xl border border-dashed border-neutral-300 bg-neutral-50 p-4 text-xs text-neutral-600">
            No reasons configured. The AI will treat any caller request as a general consultation.
            {presetSuggestions.length > 0 && (
              <button
                type="button"
                onClick={addAllPresets}
                className="ml-2 inline-flex items-center gap-1 font-semibold text-forest-700 underline underline-offset-2 hover:text-forest-900"
              >
                <Sparkles className="h-3 w-3" /> Load {specialty || 'General'} presets
              </button>
            )}
          </div>
        )}

        {servicesOffered.length > 0 && (
          <ul className="space-y-2">
            {servicesOffered.map((service) => {
              const open = expandedService === service.id;
              return (
                <li key={service.id} className={`rounded-xl border ${service.active ? 'border-neutral-200' : 'border-neutral-200/60 bg-neutral-50'}`}>
                  <div className="flex items-center gap-2 px-3 py-2.5">
                    <GripVertical className="h-4 w-4 text-neutral-300" aria-hidden />
                    <input
                      aria-label="Reason label"
                      value={service.label}
                      onChange={(e) => updateService(service.id, { label: e.target.value })}
                      placeholder="e.g. Fever"
                      maxLength={80}
                      className="flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-neutral-400"
                    />
                    <label className="flex items-center gap-1.5 text-[11px] font-medium text-neutral-600">
                      <input
                        type="checkbox"
                        checked={service.active}
                        onChange={(e) => updateService(service.id, { active: e.target.checked })}
                      />
                      Active
                    </label>
                    <button
                      type="button"
                      onClick={() => setExpandedService(open ? null : service.id)}
                      className="rounded-md p-1 text-neutral-500 hover:bg-neutral-100 hover:text-ink"
                      aria-label={open ? 'Collapse aliases' : 'Edit aliases'}
                    >
                      <ChevronDown className={`h-4 w-4 transition-transform ${open ? 'rotate-180' : ''}`} />
                    </button>
                    <button
                      type="button"
                      onClick={() => removeService(service.id)}
                      className="rounded-md p-1 text-neutral-500 hover:bg-rose-50 hover:text-rose-600"
                      aria-label="Remove reason"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                  {open && (
                    <div className="border-t border-neutral-200/80 bg-neutral-50/60 px-3 py-3">
                      <label className="block text-[11px] font-semibold text-neutral-600">
                        Aliases (comma separated — words callers might actually use)
                      </label>
                      <input
                        value={service.aliases.join(', ')}
                        onChange={(e) => updateService(service.id, {
                          aliases: e.target.value.split(',').map(s => s.trim()).filter(Boolean),
                        })}
                        placeholder="e.g. temperature, high fever, viral fever"
                        className="ds-input mt-1.5 h-9 text-xs"
                      />
                      <p className="mt-1 text-[11px] text-neutral-500">
                        The voice agent matches callers&apos; words against the label and these aliases to decide which reason this visit falls under.
                      </p>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}

        {presetSuggestions.length > 0 && servicesOffered.length > 0 && (
          <div className="mt-4 rounded-xl border border-dashed border-forest-300 bg-forest-50/60 p-3">
            <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-forest-800">
              <Sparkles className="h-3 w-3" /> Suggested for {specialty || 'General'}
            </p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {presetSuggestions.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => addPreset(p)}
                  className="rounded-full border border-forest-300 bg-white px-2.5 py-1 text-[11px] font-medium text-forest-800 hover:bg-forest-100"
                >
                  + {p.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      <section className="rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-2xs">
        <header className="mb-3 flex items-start justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-ink">Patient details to collect</h2>
            <p className="mt-0.5 text-xs text-neutral-500">
              Decide which patient fields the receptionist and voice agent must capture. Hidden fields
              disappear from the intake form entirely.
            </p>
          </div>
          <button type="button" onClick={resetIntakeDefaults} className="text-[11px] font-medium text-neutral-500 hover:text-ink">
            Reset to defaults
          </button>
        </header>

        <div className="space-y-2">
          {(Object.keys(CORE_FIELD_LABELS) as Array<keyof IntakeSchema['core']>).map((field) => (
            <div key={field} className="flex items-center justify-between rounded-xl border border-neutral-200 px-3 py-2.5">
              <span className="text-sm font-medium text-ink">{CORE_FIELD_LABELS[field]}</span>
              <div className="flex gap-1">
                {REQUIREMENT_OPTIONS.map((opt) => {
                  const active = intakeSchema.core[field] === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => updateCore(field, opt.value)}
                      title={opt.desc}
                      className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                        active ? 'bg-ink text-white' : 'bg-neutral-100 text-neutral-600 hover:bg-neutral-200'
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-2xs">
        <header className="mb-3 flex items-start justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-ink">Custom intake fields</h2>
            <p className="mt-0.5 text-xs text-neutral-500">
              Add clinic-specific fields that aren&apos;t in the core list (e.g. allergies, insurance number,
              pregnancy weeks, referral source). Values are captured per visit.
            </p>
          </div>
          <button type="button" onClick={addCustomField} className="ds-btn ds-btn-secondary h-9 shrink-0 gap-1.5 text-xs">
            <Plus className="h-3.5 w-3.5" /> Add field
          </button>
        </header>

        {intakeSchema.custom.length === 0 && (
          <div className="rounded-xl border border-dashed border-neutral-300 bg-neutral-50 p-4 text-xs text-neutral-600">
            No custom fields yet. Add one if your clinic needs to capture something not covered above.
          </div>
        )}

        {intakeSchema.custom.length > 0 && (
          <ul className="space-y-2">
            {intakeSchema.custom.map((field) => (
              <li key={field.id} className="rounded-xl border border-neutral-200 p-3">
                <div className="flex items-start gap-3">
                  <div className="grid flex-1 grid-cols-1 gap-2 sm:grid-cols-[2fr_1fr]">
                    <div>
                      <label className="block text-[11px] font-semibold text-neutral-600">Label</label>
                      <input
                        value={field.label}
                        onChange={(e) => {
                          const label = e.target.value;
                          const existingIds = new Set(intakeSchema.custom.filter(f => f.id !== field.id).map(f => f.id));
                          const nextId = label.trim() ? uniqueId(slugify(label), existingIds) : field.id;
                          updateCustomField(field.id, { label, id: nextId });
                        }}
                        placeholder="e.g. Known allergies"
                        maxLength={80}
                        className="ds-input mt-1 h-9 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-semibold text-neutral-600">Type</label>
                      <div className="relative mt-1">
                        <select
                          value={field.type}
                          onChange={(e) => updateCustomField(field.id, { type: e.target.value as IntakeCustomField['type'], options: e.target.value === 'select' ? field.options || [] : undefined })}
                          className="ds-input h-9 w-full appearance-none pr-8 text-sm"
                        >
                          {CUSTOM_FIELD_TYPES.map(t => (
                            <option key={t.value} value={t.value}>{t.label}</option>
                          ))}
                        </select>
                        <ChevronDown aria-hidden className="pointer-events-none absolute right-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500" />
                      </div>
                    </div>
                    {field.type === 'select' && (
                      <div className="sm:col-span-2">
                        <label className="block text-[11px] font-semibold text-neutral-600">Options (comma separated)</label>
                        <input
                          value={(field.options || []).join(', ')}
                          onChange={(e) => updateCustomField(field.id, {
                            options: e.target.value.split(',').map(s => s.trim()).filter(Boolean),
                          })}
                          placeholder="e.g. Yes, No, Unsure"
                          className="ds-input mt-1 h-9 text-xs"
                        />
                      </div>
                    )}
                    <label className="flex items-center gap-1.5 text-xs font-medium text-neutral-700 sm:col-span-2">
                      <input
                        type="checkbox"
                        checked={field.required}
                        onChange={(e) => updateCustomField(field.id, { required: e.target.checked })}
                      />
                      Required
                    </label>
                  </div>
                  <button
                    type="button"
                    onClick={() => removeCustomField(field.id)}
                    className="rounded-md p-1 text-neutral-500 hover:bg-rose-50 hover:text-rose-600"
                    aria-label="Remove field"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
