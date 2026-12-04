'use client';

import React, { useState, useEffect } from 'react';
import { X, FileText, Activity, Loader2 } from 'lucide-react';
import { motion, AnimatePresence } from 'motion/react';
import { PrescriptionForm } from './PrescriptionForm';
import { PrescriptionView } from './PrescriptionView';
import { VitalsForm } from './VitalsForm';
import { VitalsDisplay } from './VitalsDisplay';
import { fetchClinicalRecord } from '../_hooks/clinicalApi';
import { Prescription, ClinicalVitals } from '../types';

interface ClinicalModalProps {
  isOpen: boolean;
  onClose: () => void;
  appointmentId: string;
  patientName: string;
  orgId?: string;
  initialTab?: 'prescription' | 'vitals';
}

export function ClinicalModal({
  isOpen,
  onClose,
  appointmentId,
  patientName,
  orgId,
  initialTab = 'prescription',
}: ClinicalModalProps) {
  const [tab, setTab] = useState<'prescription' | 'vitals'>(initialTab);
  const [prescription, setPrescription] = useState<Prescription | null>(null);
  const [vitals, setVitals] = useState<ClinicalVitals | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [editingPrescription, setEditingPrescription] = useState(false);
  const [editingVitals, setEditingVitals] = useState(false);

  useEffect(() => {
    if (!isOpen || !appointmentId) return;

    setTab(initialTab);
    setEditingPrescription(false);
    setEditingVitals(false);
    setLoading(true);
    setLoadError(null);

    fetchClinicalRecord(appointmentId)
      .then(({ prescription: rxData, vitals: vitalsData }) => {
        setPrescription(rxData);
        setVitals(vitalsData);
        if (!rxData) setEditingPrescription(true);
        if (!vitalsData) setEditingVitals(true);
      })
      .catch((err: unknown) => {
        setPrescription(null);
        setVitals(null);
        setLoadError(err instanceof Error ? err.message : 'Could not load clinical records.');
      })
      .finally(() => {
        setLoading(false);
      });
  }, [isOpen, appointmentId, initialTab]);

  if (!isOpen) return null;

  return (
    <AnimatePresence>
      <div className="fixed inset-0 z-50 overflow-y-auto flex items-center justify-center p-4">
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
          className="fixed inset-0 bg-neutral-900/40 backdrop-blur-xs transition-opacity"
        />

        <motion.div
          initial={{ opacity: 0, scale: 0.96 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 0.96 }}
          className="relative w-full max-w-2xl bg-white rounded-2xl shadow-xl border border-neutral-200 overflow-hidden z-10 flex flex-col max-h-[90vh]"
        >
          <div className="p-4 border-b border-neutral-200 flex items-center justify-between bg-neutral-50/70 shrink-0">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-semibold text-neutral-900">
                  Clinical Desk — {patientName}
                </h3>
              </div>
              <p className="text-xs text-neutral-500">Record prescriptions, vitals and clinical notes</p>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-lg text-neutral-400 hover:text-neutral-700 hover:bg-neutral-200/50 transition cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="flex border-b border-neutral-200 bg-white px-4 shrink-0">
            <button
              type="button"
              onClick={() => setTab('prescription')}
              className={`flex items-center gap-2 py-2.5 px-3 border-b-2 text-xs font-semibold cursor-pointer transition ${
                tab === 'prescription'
                  ? 'border-brand-600 text-brand-600'
                  : 'border-transparent text-neutral-500 hover:text-neutral-800'
              }`}
            >
              <FileText className="w-3.5 h-3.5" />
              <span>Prescription</span>
              {prescription && (
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              )}
            </button>

            <button
              type="button"
              onClick={() => setTab('vitals')}
              className={`flex items-center gap-2 py-2.5 px-3 border-b-2 text-xs font-semibold cursor-pointer transition ${
                tab === 'vitals'
                  ? 'border-brand-600 text-brand-600'
                  : 'border-transparent text-neutral-500 hover:text-neutral-800'
              }`}
            >
              <Activity className="w-3.5 h-3.5" />
              <span>Vitals</span>
              {vitals && (
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              )}
            </button>
          </div>

          <div className="p-4 overflow-y-auto flex-1">
            {loadError && !loading && (
              <div role="alert" className="mb-3 p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">
                {loadError} Saving now may overwrite existing records.
              </div>
            )}
            {loading ? (
              <div className="py-12 flex flex-col items-center justify-center gap-2 text-neutral-400">
                <Loader2 className="w-5 h-5 animate-spin" />
                <span className="text-xs">Loading records...</span>
              </div>
            ) : tab === 'prescription' ? (
              editingPrescription ? (
                <PrescriptionForm
                  appointmentId={appointmentId}
                  initialPrescription={prescription}
                  onSaved={(savedRx) => {
                    setPrescription(savedRx);
                    setEditingPrescription(false);
                  }}
                  onCancel={prescription ? () => setEditingPrescription(false) : undefined}
                />
              ) : prescription ? (
                <PrescriptionView
                  prescription={prescription}
                  orgId={orgId}
                  onEdit={() => setEditingPrescription(true)}
                />
              ) : (
                <div className="text-center py-8">
                  <p className="text-xs text-neutral-500 mb-3">No prescription issued yet.</p>
                  <button
                    type="button"
                    onClick={() => setEditingPrescription(true)}
                    className="px-3 py-1.5 rounded-lg bg-brand-600 text-white text-xs font-semibold cursor-pointer"
                  >
                    Write Prescription
                  </button>
                </div>
              )
            ) : editingVitals ? (
              <VitalsForm
                appointmentId={appointmentId}
                initialVitals={vitals}
                onSaved={(savedVitals) => {
                  setVitals(savedVitals);
                  setEditingVitals(false);
                }}
                onCancel={vitals ? () => setEditingVitals(false) : undefined}
              />
            ) : vitals ? (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-neutral-800">Recorded Vitals</span>
                  <button
                    type="button"
                    onClick={() => setEditingVitals(true)}
                    className="text-xs font-semibold text-brand-600 hover:text-brand-700 cursor-pointer"
                  >
                    Update Vitals
                  </button>
                </div>
                <VitalsDisplay vitals={vitals} />
                {vitals.notes && (
                  <div className="p-3 rounded-lg bg-neutral-50 border border-neutral-200 text-xs">
                    <span className="font-semibold text-neutral-700">Notes: </span>
                    <span className="text-neutral-600">{vitals.notes}</span>
                  </div>
                )}
              </div>
            ) : (
              <div className="text-center py-8">
                <p className="text-xs text-neutral-500 mb-3">No vitals recorded yet.</p>
                <button
                  type="button"
                  onClick={() => setEditingVitals(true)}
                  className="px-3 py-1.5 rounded-lg bg-brand-600 text-white text-xs font-semibold cursor-pointer"
                >
                  Record Vitals
                </button>
              </div>
            )}
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
