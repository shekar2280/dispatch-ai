'use client';

import React from 'react';
import { Activity, Heart, Thermometer, Wind, Droplets, Scale } from 'lucide-react';
import { ClinicalVitals } from '../types';

interface VitalsDisplayProps {
  vitals?: ClinicalVitals | null;
  compact?: boolean;
}

export function VitalsDisplay({ vitals, compact = false }: VitalsDisplayProps) {
  if (!vitals) {
    return (
      <div className="flex items-center gap-1.5 text-xs text-neutral-400 py-1">
        <Activity className="w-3.5 h-3.5 text-neutral-300" />
        <span>No vitals recorded for this visit</span>
      </div>
    );
  }

  const bpSystolic = vitals.bp_systolic;
  const bpDiastolic = vitals.bp_diastolic;
  const pulse = vitals.pulse_bpm;
  const temp = vitals.temperature_f;
  const spo2 = vitals.spo2_percent;
  const weight = vitals.weight_kg;
  const sugar = vitals.blood_sugar_mg_dl;

  const isBpHigher = bpSystolic != null && bpDiastolic != null && (bpSystolic >= 140 || bpDiastolic >= 90);
  const isBpElevated = bpSystolic != null && bpDiastolic != null && (bpSystolic >= 130 || bpDiastolic >= 85) && !isBpHigher;
  const isSpo2Low = spo2 != null && spo2 < 95;
  const isTempFever = temp != null && temp >= 100.0;

  if (compact) {
    return (
      <div className="flex items-center gap-2 flex-wrap text-xs">
        {bpSystolic != null && bpDiastolic != null && (
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-mono text-[11px] font-medium border ${
              isBpHigher
                ? 'bg-rose-50 text-rose-800 border-rose-200'
                : isBpElevated
                ? 'bg-amber-50 text-amber-800 border-amber-200'
                : 'bg-emerald-50 text-emerald-800 border-emerald-200'
            }`}
          >
            <Activity className="w-3 h-3" />
            BP: {bpSystolic}/{bpDiastolic}
          </span>
        )}
        {pulse != null && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-mono text-[11px] font-medium bg-neutral-50 text-neutral-700 border border-neutral-200">
            <Heart className="w-3 h-3 text-rose-500" />
            {pulse} bpm
          </span>
        )}
        {temp != null && (
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-mono text-[11px] font-medium border ${
              isTempFever
                ? 'bg-amber-50 text-amber-800 border-amber-200'
                : 'bg-neutral-50 text-neutral-700 border border-neutral-200'
            }`}
          >
            <Thermometer className="w-3 h-3 text-amber-500" />
            {temp}°F
          </span>
        )}
        {spo2 != null && (
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-mono text-[11px] font-medium border ${
              isSpo2Low
                ? 'bg-rose-50 text-rose-800 border-rose-200 font-semibold'
                : 'bg-neutral-50 text-neutral-700 border border-neutral-200'
            }`}
          >
            <Wind className="w-3 h-3 text-sky-500" />
            SpO₂: {spo2}%
          </span>
        )}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
      <div
        className={`p-2.5 rounded-lg border ${
          isBpHigher
            ? 'bg-rose-50/50 border-rose-200'
            : isBpElevated
            ? 'bg-amber-50/50 border-amber-200'
            : 'bg-neutral-50/60 border-neutral-200'
        }`}
      >
        <div className="flex items-center justify-between text-[11px] text-neutral-500 mb-1">
          <span className="font-medium">Blood Pressure</span>
          <Activity className="w-3.5 h-3.5 text-neutral-400" />
        </div>
        <div className="text-sm font-mono font-semibold text-neutral-900">
          {bpSystolic != null && bpDiastolic != null ? `${bpSystolic}/${bpDiastolic} mmHg` : '—'}
        </div>
      </div>

      <div className="p-2.5 rounded-lg border bg-neutral-50/60 border-neutral-200">
        <div className="flex items-center justify-between text-[11px] text-neutral-500 mb-1">
          <span className="font-medium">Pulse Rate</span>
          <Heart className="w-3.5 h-3.5 text-rose-500" />
        </div>
        <div className="text-sm font-mono font-semibold text-neutral-900">
          {pulse != null ? `${pulse} bpm` : '—'}
        </div>
      </div>

      <div
        className={`p-2.5 rounded-lg border ${
          isTempFever ? 'bg-amber-50/50 border-amber-200' : 'bg-neutral-50/60 border-neutral-200'
        }`}
      >
        <div className="flex items-center justify-between text-[11px] text-neutral-500 mb-1">
          <span className="font-medium">Temperature</span>
          <Thermometer className="w-3.5 h-3.5 text-amber-500" />
        </div>
        <div className="text-sm font-mono font-semibold text-neutral-900">
          {temp != null ? `${temp} °F` : '—'}
        </div>
      </div>

      <div
        className={`p-2.5 rounded-lg border ${
          isSpo2Low ? 'bg-rose-50/50 border-rose-200' : 'bg-neutral-50/60 border-neutral-200'
        }`}
      >
        <div className="flex items-center justify-between text-[11px] text-neutral-500 mb-1">
          <span className="font-medium">SpO₂ Oxygen</span>
          <Wind className="w-3.5 h-3.5 text-sky-500" />
        </div>
        <div className="text-sm font-mono font-semibold text-neutral-900">
          {spo2 != null ? `${spo2} %` : '—'}
        </div>
      </div>

      <div className="p-2.5 rounded-lg border bg-neutral-50/60 border-neutral-200">
        <div className="flex items-center justify-between text-[11px] text-neutral-500 mb-1">
          <span className="font-medium">Weight</span>
          <Scale className="w-3.5 h-3.5 text-neutral-400" />
        </div>
        <div className="text-sm font-mono font-semibold text-neutral-900">
          {weight != null ? `${weight} kg` : '—'}
        </div>
      </div>

      <div className="p-2.5 rounded-lg border bg-neutral-50/60 border-neutral-200">
        <div className="flex items-center justify-between text-[11px] text-neutral-500 mb-1">
          <span className="font-medium">Blood Sugar</span>
          <Droplets className="w-3.5 h-3.5 text-indigo-500" />
        </div>
        <div className="text-sm font-mono font-semibold text-neutral-900">
          {sugar != null ? `${sugar} mg/dL` : '—'}
        </div>
      </div>
    </div>
  );
}
