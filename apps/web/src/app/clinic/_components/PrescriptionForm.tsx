'use client';

import React, { useState } from 'react';
import { Plus, Trash2, Loader2, Check, FileText, ChevronDown } from 'lucide-react';
import { savePrescription } from '../_hooks/clinicalApi';
import { Prescription, PrescriptionMedication } from '../types';

interface PrescriptionFormProps {
  appointmentId: string;
  initialPrescription?: Prescription | null;
  onSaved?: (prescription: Prescription) => void;
  onCancel?: () => void;
}

const FREQUENCY_OPTIONS = [
  { label: '1-0-1 (Twice a day: Morning & Night)', value: '1-0-1' },
  { label: '1-0-0 (Once a day: Morning)', value: '1-0-0' },
  { label: '0-0-1 (Once a day: Night)', value: '0-0-1' },
  { label: '1-1-1 (Thrice a day: Morning, Noon & Night)', value: '1-1-1' },
  { label: '0-1-0 (Once a day: Afternoon)', value: '0-1-0' },
  { label: 'SOS (As needed)', value: 'SOS' },
];

const ROUTE_OPTIONS = ['Oral', 'Topical', 'Injection', 'Inhaler', 'Eye Drops', 'Ear Drops'];
const INSTRUCTION_OPTIONS = ['After meals', 'Before meals', 'With milk', 'At bedtime', 'Empty stomach'];

export function PrescriptionForm({
  appointmentId,
  initialPrescription,
  onSaved,
  onCancel,
}: PrescriptionFormProps) {
  const [diagnosis, setDiagnosis] = useState<string>(initialPrescription?.diagnosis || '');
  const [clinicalNotes, setClinicalNotes] = useState<string>(initialPrescription?.clinical_notes || '');
  const [followUpDate, setFollowUpDate] = useState<string>(initialPrescription?.follow_up_date || '');
  const [followUpInstructions, setFollowUpInstructions] = useState<string>(
    initialPrescription?.follow_up_instructions || ''
  );
  const [items, setItems] = useState<PrescriptionMedication[]>(
    initialPrescription?.items?.length
      ? initialPrescription.items
      : [
          {
            medicine_name: '',
            generic_name: '',
            dosage: '500mg',
            frequency: '1-0-1',
            duration: '5 days',
            route: 'Oral',
            instructions: 'After meals',
            quantity: 10,
            refills: 0,
            sort_order: 0,
          },
        ]
  );
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleAddItem = () => {
    setItems((prev) => [
      ...prev,
      {
        medicine_name: '',
        generic_name: '',
        dosage: '',
        frequency: '1-0-1',
        duration: '5 days',
        route: 'Oral',
        instructions: 'After meals',
        quantity: 10,
        refills: 0,
        sort_order: prev.length,
      },
    ]);
  };

  const handleRemoveItem = (index: number) => {
    setItems((prev) => prev.filter((_, i) => i !== index));
  };

  const handleItemChange = (index: number, field: keyof PrescriptionMedication, value: any) => {
    setItems((prev) => {
      const copy = [...prev];
      copy[index] = { ...copy[index], [field]: value };
      return copy;
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    const validItems = items.filter((item) => item.medicine_name.trim().length > 0);
    if (validItems.length === 0) {
      setErrorMsg('Please specify at least one medication name.');
      return;
    }

    setSaving(true);
    try {
      const payload = {
        diagnosis: diagnosis.trim() || null,
        clinical_notes: clinicalNotes.trim() || null,
        follow_up_date: followUpDate || null,
        follow_up_instructions: followUpInstructions.trim() || null,
        items: validItems.map((item, idx) => ({
          medicine_name: item.medicine_name.trim(),
          generic_name: item.generic_name?.trim() || null,
          dosage: item.dosage.trim() || '1 tab',
          frequency: item.frequency.trim(),
          duration: item.duration.trim() || '5 days',
          route: item.route || 'Oral',
          instructions: item.instructions?.trim() || null,
          quantity: item.quantity ? Number(item.quantity) : null,
          refills: item.refills ? Number(item.refills) : 0,
          sort_order: idx,
        })),
      };

      const res: Prescription = await savePrescription(appointmentId, payload);

      if (onSaved) {
        onSaved(res);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || 'Failed to save prescription');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      {errorMsg && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">
          {errorMsg}
        </div>
      )}

      <div>
        <label htmlFor="rx-diagnosis" className="block text-xs font-semibold text-neutral-800 mb-1">
          Diagnosis / Clinical Impression
        </label>
        <input
          id="rx-diagnosis"
          type="text"
          placeholder="e.g. Acute Bronchitis, Type 2 Diabetes, Tension Headache"
          value={diagnosis}
          onChange={(e) => setDiagnosis(e.target.value)}
          className="w-full px-3 py-1.5 rounded-lg border border-neutral-300 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 outline-none"
        />
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <label className="text-xs font-semibold text-neutral-800">
            Medications (Rx)
          </label>
          <button
            type="button"
            onClick={handleAddItem}
            className="inline-flex items-center gap-1 text-xs font-semibold text-brand-600 hover:text-brand-700 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add Medicine</span>
          </button>
        </div>

        <div className="space-y-3">
          {items.map((item, idx) => (
            <div
              key={idx}
              className="p-3 rounded-xl border border-neutral-200 bg-neutral-50/50 space-y-2.5 relative group"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-mono font-semibold text-neutral-500">
                  #{idx + 1}
                </span>
                {items.length > 1 && (
                  <button
                    type="button"
                    onClick={() => handleRemoveItem(idx)}
                    className="text-neutral-400 hover:text-rose-600 transition p-0.5 cursor-pointer"
                    title="Remove item"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div>
                  <input
                    type="text"
                    required
                    placeholder="Medicine Name (e.g. Paracetamol / Dolo)"
                    value={item.medicine_name}
                    onChange={(e) => handleItemChange(idx, 'medicine_name', e.target.value)}
                    className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 bg-white text-xs font-medium focus:border-brand-500 outline-none"
                  />
                </div>
                <div>
                  <input
                    type="text"
                    placeholder="Generic Name (Optional, e.g. Acetaminophen)"
                    value={item.generic_name || ''}
                    onChange={(e) => handleItemChange(idx, 'generic_name', e.target.value)}
                    className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 bg-white text-xs focus:border-brand-500 outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                <div>
                  <label className="block text-[10px] text-neutral-500 mb-0.5">Dosage</label>
                  <input
                    type="text"
                    placeholder="e.g. 500mg / 1 tab"
                    value={item.dosage}
                    onChange={(e) => handleItemChange(idx, 'dosage', e.target.value)}
                    className="w-full px-2 py-1 rounded-md border border-neutral-300 bg-white text-xs focus:border-brand-500 outline-none"
                  />
                </div>

                <div>
                  <label className="block text-[10px] text-neutral-500 mb-0.5">Frequency</label>
                  <input
                    type="text"
                    placeholder="1-0-1"
                    list={`freq-list-${idx}`}
                    value={item.frequency}
                    onChange={(e) => handleItemChange(idx, 'frequency', e.target.value)}
                    className="w-full px-2 py-1 rounded-md border border-neutral-300 bg-white text-xs font-mono font-medium focus:border-brand-500 outline-none"
                  />
                  <datalist id={`freq-list-${idx}`}>
                    {FREQUENCY_OPTIONS.map((f) => (
                      <option key={f.value} value={f.value}>{f.label}</option>
                    ))}
                  </datalist>
                </div>

                <div>
                  <label className="block text-[10px] text-neutral-500 mb-0.5">Duration</label>
                  <input
                    type="text"
                    placeholder="e.g. 5 days / 1 mo"
                    value={item.duration}
                    onChange={(e) => handleItemChange(idx, 'duration', e.target.value)}
                    className="w-full px-2 py-1 rounded-md border border-neutral-300 bg-white text-xs focus:border-brand-500 outline-none"
                  />
                </div>

                <div>
                  <label className="block text-[10px] text-neutral-500 mb-0.5">Route</label>
                  <div className="relative">
                    <select
                      value={item.route || 'Oral'}
                      onChange={(e) => handleItemChange(idx, 'route', e.target.value)}
                      className="w-full appearance-none pl-2.5 pr-7 py-1 rounded-md border border-neutral-300 bg-white text-xs focus:border-brand-500 outline-none"
                    >
                      {ROUTE_OPTIONS.map((r) => (
                        <option key={r} value={r}>{r}</option>
                      ))}
                    </select>
                    <ChevronDown aria-hidden className="pointer-events-none absolute right-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
                  </div>
                </div>
              </div>

              <div>
                <input
                  type="text"
                  placeholder="Instructions (e.g. After food with warm water)"
                  list={`inst-list-${idx}`}
                  value={item.instructions || ''}
                  onChange={(e) => handleItemChange(idx, 'instructions', e.target.value)}
                  className="w-full px-2.5 py-1 rounded-md border border-neutral-300 bg-white text-xs focus:border-brand-500 outline-none"
                />
                <datalist id={`inst-list-${idx}`}>
                  {INSTRUCTION_OPTIONS.map((ins) => (
                    <option key={ins} value={ins} />
                  ))}
                </datalist>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="rx-followup-date" className="block text-xs font-semibold text-neutral-800 mb-1">
            Follow-Up Date
          </label>
          <input
            id="rx-followup-date"
            type="date"
            value={followUpDate}
            onChange={(e) => setFollowUpDate(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-xs focus:border-brand-500 outline-none"
          />
        </div>

        <div>
          <label htmlFor="rx-followup-inst" className="block text-xs font-semibold text-neutral-800 mb-1">
            Follow-Up Instructions
          </label>
          <input
            id="rx-followup-inst"
            type="text"
            placeholder="e.g. Review after 15 days or if fever persists"
            value={followUpInstructions}
            onChange={(e) => setFollowUpInstructions(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-xs focus:border-brand-500 outline-none"
          />
        </div>
      </div>

      <div>
        <label htmlFor="rx-notes" className="block text-xs font-semibold text-neutral-800 mb-1">
          Clinical Notes / Diet & Lifestyle Advice
        </label>
        <textarea
          id="rx-notes"
          rows={2}
          placeholder="e.g. Low salt diet. Drink 3L water daily. Avoid cold drinks."
          value={clinicalNotes}
          onChange={(e) => setClinicalNotes(e.target.value)}
          className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-xs focus:border-brand-500 outline-none"
        />
      </div>

      <div className="flex items-center justify-end gap-2 pt-2 border-t border-neutral-200">
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            disabled={saving}
            className="px-3 py-1.5 rounded-lg border border-neutral-300 text-xs font-medium text-neutral-700 hover:bg-neutral-50 transition cursor-pointer"
          >
            Cancel
          </button>
        )}
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold shadow-xs transition cursor-pointer disabled:opacity-60"
        >
          {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
          <span>{initialPrescription ? 'Update Prescription' : 'Issue Prescription'}</span>
        </button>
      </div>
    </form>
  );
}
