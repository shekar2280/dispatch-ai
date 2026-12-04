'use client';

import React, { useState } from 'react';
import { Activity, Loader2, Check } from 'lucide-react';
import { saveVitals } from '../_hooks/clinicalApi';
import { ClinicalVitals } from '../types';

interface VitalsFormProps {
  appointmentId: string;
  initialVitals?: ClinicalVitals | null;
  onSaved?: (vitals: ClinicalVitals) => void;
  onCancel?: () => void;
}

export function VitalsForm({
  appointmentId,
  initialVitals,
  onSaved,
  onCancel,
}: VitalsFormProps) {
  const [systolic, setSystolic] = useState<string>(initialVitals?.bp_systolic?.toString() || '');
  const [diastolic, setDiastolic] = useState<string>(initialVitals?.bp_diastolic?.toString() || '');
  const [pulse, setPulse] = useState<string>(initialVitals?.pulse_bpm?.toString() || '');
  const [temp, setTemp] = useState<string>(initialVitals?.temperature_f?.toString() || '');
  const [spo2, setSpo2] = useState<string>(initialVitals?.spo2_percent?.toString() || '');
  const [weight, setWeight] = useState<string>(initialVitals?.weight_kg?.toString() || '');
  const [height, setHeight] = useState<string>(initialVitals?.height_cm?.toString() || '');
  const [respiratory, setRespiratory] = useState<string>(initialVitals?.respiratory_rate?.toString() || '');
  const [bloodSugar, setBloodSugar] = useState<string>(initialVitals?.blood_sugar_mg_dl?.toString() || '');
  const [notes, setNotes] = useState<string>(initialVitals?.notes || '');
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSaving(true);

    try {
      const payload = {
        bp_systolic: systolic ? parseInt(systolic, 10) : null,
        bp_diastolic: diastolic ? parseInt(diastolic, 10) : null,
        pulse_bpm: pulse ? parseInt(pulse, 10) : null,
        temperature_f: temp ? parseFloat(temp) : null,
        weight_kg: weight ? parseFloat(weight) : null,
        height_cm: height ? parseFloat(height) : null,
        spo2_percent: spo2 ? parseInt(spo2, 10) : null,
        respiratory_rate: respiratory ? parseInt(respiratory, 10) : null,
        blood_sugar_mg_dl: bloodSugar ? parseInt(bloodSugar, 10) : null,
        notes: notes.trim() || null,
      };

      const res = await saveVitals(appointmentId, payload);
      if (onSaved) {
        onSaved(res);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || 'Failed to record vitals');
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

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="bp-systolic" className="block text-xs font-semibold text-neutral-700 mb-1">
            Blood Pressure (mmHg)
          </label>
          <div className="flex items-center gap-2">
            <input
              id="bp-systolic"
              type="number"
              min="50"
              max="300"
              placeholder="Systolic (120)"
              value={systolic}
              onChange={(e) => setSystolic(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 outline-none"
            />
            <span className="text-neutral-400 font-medium">/</span>
            <input
              id="bp-diastolic"
              type="number"
              min="30"
              max="200"
              placeholder="Diastolic (80)"
              value={diastolic}
              onChange={(e) => setDiastolic(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 outline-none"
            />
          </div>
        </div>

        <div>
          <label htmlFor="pulse-rate" className="block text-xs font-semibold text-neutral-700 mb-1">
            Pulse (BPM)
          </label>
          <input
            id="pulse-rate"
            type="number"
            min="30"
            max="250"
            placeholder="e.g. 72"
            value={pulse}
            onChange={(e) => setPulse(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 outline-none"
          />
        </div>

        <div>
          <label htmlFor="temperature-f" className="block text-xs font-semibold text-neutral-700 mb-1">
            Temperature (°F)
          </label>
          <input
            id="temperature-f"
            type="number"
            step="0.1"
            min="90"
            max="110"
            placeholder="e.g. 98.4"
            value={temp}
            onChange={(e) => setTemp(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 outline-none"
          />
        </div>

        <div>
          <label htmlFor="spo2-level" className="block text-xs font-semibold text-neutral-700 mb-1">
            Oxygen Saturation SpO₂ (%)
          </label>
          <input
            id="spo2-level"
            type="number"
            min="50"
            max="100"
            placeholder="e.g. 98"
            value={spo2}
            onChange={(e) => setSpo2(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 outline-none"
          />
        </div>

        <div>
          <label htmlFor="patient-weight" className="block text-xs font-semibold text-neutral-700 mb-1">
            Weight (kg)
          </label>
          <input
            id="patient-weight"
            type="number"
            step="0.1"
            min="1"
            max="400"
            placeholder="e.g. 68.5"
            value={weight}
            onChange={(e) => setWeight(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 outline-none"
          />
        </div>

        <div>
          <label htmlFor="blood-sugar" className="block text-xs font-semibold text-neutral-700 mb-1">
            Random Blood Sugar (mg/dL)
          </label>
          <input
            id="blood-sugar"
            type="number"
            min="20"
            max="1000"
            placeholder="e.g. 110"
            value={bloodSugar}
            onChange={(e) => setBloodSugar(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 outline-none"
          />
        </div>
      </div>

      <div>
        <label htmlFor="vitals-notes" className="block text-xs font-semibold text-neutral-700 mb-1">
          Clinical Observations / Nurse Notes
        </label>
        <textarea
          id="vitals-notes"
          rows={2}
          placeholder="e.g. Patient walked in without distress; fasting state confirmed"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          className="w-full px-2.5 py-1.5 rounded-lg border border-neutral-300 text-xs focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 outline-none"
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
          <span>Record Vitals</span>
        </button>
      </div>
    </form>
  );
}
