'use client';

import React, { useState } from 'react';
import { Printer, Download, Edit3, Loader2, CheckCircle2 } from 'lucide-react';
import { Prescription } from '../types';
import { downloadPrescriptionPdf } from '../_hooks/clinicalApi';

interface PrescriptionViewProps {
  prescription: Prescription;
  orgId?: string;
  onEdit?: () => void;
}

export function PrescriptionView({
  prescription,
  orgId,
  onEdit,
}: PrescriptionViewProps) {
  const [downloading, setDownloading] = useState(false);

  const handleDownloadPdf = async () => {
    setDownloading(true);
    try {
      await downloadPrescriptionPdf(prescription.appointment_id || prescription.id, orgId);
    } catch (err) {
      console.error(err);
      alert('Unable to download prescription PDF. Please try again.');
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between border-b border-neutral-200 pb-3">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-neutral-800">
            Prescription #{prescription.id.slice(0, 8)}
          </span>
          {prescription.is_printed && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
              <CheckCircle2 className="w-3 h-3" />
              Printed
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {onEdit && (
            <button
              type="button"
              onClick={onEdit}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-neutral-300 text-xs font-medium text-neutral-700 hover:bg-neutral-50 transition cursor-pointer"
            >
              <Edit3 className="w-3.5 h-3.5" />
              <span>Edit</span>
            </button>
          )}

          <button
            type="button"
            onClick={handleDownloadPdf}
            disabled={downloading}
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold shadow-xs transition cursor-pointer disabled:opacity-60"
          >
            {downloading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Printer className="w-3.5 h-3.5" />
            )}
            <span>Print PDF</span>
          </button>
        </div>
      </div>

      {prescription.diagnosis && (
        <div className="p-3 rounded-lg bg-neutral-50 border border-neutral-200 text-xs">
          <span className="font-semibold text-neutral-800">Diagnosis: </span>
          <span className="text-neutral-700">{prescription.diagnosis}</span>
        </div>
      )}

      <div>
        <h4 className="text-xs font-semibold text-neutral-800 mb-2">Prescribed Medicines</h4>
        <div className="border border-neutral-200 rounded-lg overflow-hidden text-xs">
          <table className="w-full border-collapse">
            <thead>
              <tr className="bg-neutral-100 text-neutral-600 text-left border-b border-neutral-200">
                <th className="py-2 px-3 font-semibold w-8">#</th>
                <th className="py-2 px-3 font-semibold">Medicine</th>
                <th className="py-2 px-3 font-semibold">Dosage</th>
                <th className="py-2 px-3 font-semibold">Frequency</th>
                <th className="py-2 px-3 font-semibold">Duration</th>
                <th className="py-2 px-3 font-semibold">Instructions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-200 bg-white">
              {prescription.items.map((item, idx) => (
                <tr key={item.id || idx} className="hover:bg-neutral-50/50">
                  <td className="py-2.5 px-3 text-neutral-400 font-mono text-[11px]">{idx + 1}</td>
                  <td className="py-2.5 px-3 font-medium text-neutral-900">
                    <div>{item.medicine_name}</div>
                    {item.generic_name && (
                      <div className="text-[10px] text-neutral-500 font-normal">({item.generic_name})</div>
                    )}
                  </td>
                  <td className="py-2.5 px-3 text-neutral-700">{item.dosage}</td>
                  <td className="py-2.5 px-3">
                    <span className="inline-block px-1.5 py-0.5 rounded bg-brand-50 text-brand-700 font-mono text-[11px] font-semibold border border-brand-200">
                      {item.frequency}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-neutral-700">{item.duration}</td>
                  <td className="py-2.5 px-3 text-neutral-600 text-[11px]">{item.instructions || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {prescription.clinical_notes && (
        <div className="p-3 rounded-lg bg-neutral-50 border border-neutral-200 text-xs">
          <span className="font-semibold text-neutral-800">Advice / Notes: </span>
          <span className="text-neutral-700">{prescription.clinical_notes}</span>
        </div>
      )}

      {(prescription.follow_up_date || prescription.follow_up_instructions) && (
        <div className="p-3 rounded-lg bg-amber-50/60 border border-amber-200 text-xs">
          <span className="font-semibold text-amber-900">Follow-up: </span>
          {prescription.follow_up_date && (
            <span className="font-medium text-amber-800 mr-2">
              {new Date(prescription.follow_up_date).toLocaleDateString(undefined, {
                day: 'numeric',
                month: 'short',
                year: 'numeric',
              })}
            </span>
          )}
          {prescription.follow_up_instructions && (
            <span className="text-amber-800">({prescription.follow_up_instructions})</span>
          )}
        </div>
      )}
    </div>
  );
}
