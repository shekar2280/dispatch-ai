'use client';

import React, { useState, useEffect } from 'react';
import { X, Phone, Clock, Activity, FileText, Printer, Loader2 } from 'lucide-react';
import { motion, AnimatePresence } from 'motion/react';
import { ClinicLivePatient, PatientRecordItem, Prescription, ClinicalVitals } from '../types';
import { VitalsDisplay } from './VitalsDisplay';
import { formatTime12h } from '../schedule/_utils/timeUtils';
import { downloadPrescriptionPdf, fetchPatientClinicalHistory } from '../_hooks/clinicalApi';

interface PatientHistoryDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  patient: ClinicLivePatient | null;
  patientRecord?: PatientRecordItem | null;
  orgId?: string;
}

export function PatientHistoryDrawer({
  isOpen,
  onClose,
  patient,
  patientRecord,
  orgId,
}: PatientHistoryDrawerProps) {
  const [activeTab, setActiveTab] = useState<'overview' | 'prescriptions' | 'vitals'>('overview');
  const [prescriptions, setPrescriptions] = useState<Prescription[]>([]);
  const [vitalsList, setVitalsList] = useState<ClinicalVitals[]>([]);
  const [loadingRecords, setLoadingRecords] = useState(false);
  const [recordsError, setRecordsError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen || !patient?.patient_id) {
      setActiveTab('overview');
      setPrescriptions([]);
      setVitalsList([]);
      return;
    }

    setLoadingRecords(true);
    setRecordsError(null);
    fetchPatientClinicalHistory(patient.patient_id)
      .then(({ prescriptions: rxData, vitals: vitalsData }) => {
        setPrescriptions(rxData);
        setVitalsList(vitalsData);
      })
      .catch(() => {
        setPrescriptions([]);
        setVitalsList([]);
        setRecordsError('Could not load clinical records. Please try again.');
      })
      .finally(() => {
        setLoadingRecords(false);
      });
  }, [isOpen, patient?.patient_id]);

  if (!isOpen || !patient) return null;

  const bloodGroup = patient.blood_group || patientRecord?.blood_group;
  const rawAllergies = patient.allergies || patientRecord?.allergies;
  const allergiesDisplay = Array.isArray(rawAllergies) ? rawAllergies.join(', ') : (rawAllergies || '');
  const rawChronic = patient.chronic_conditions || patientRecord?.chronic_conditions;
  const chronicConditionsDisplay = Array.isArray(rawChronic) ? rawChronic.join(', ') : (rawChronic || '');
  const notes = patientRecord?.notes || (patient.doctor_notes ? [patient.doctor_notes] : []);

  const handleDownloadPdf = async (rxId: string) => {
    try {
      await downloadPrescriptionPdf(rxId, orgId);
    } catch {
      alert('Unable to download prescription PDF.');
    }
  };

  return (
    <AnimatePresence>
      <div className="fixed inset-0 z-50 overflow-hidden flex justify-end">
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
          className="fixed inset-0 bg-ink/50 backdrop-blur-xs transition-opacity"
        />

        <motion.div
          initial={{ x: '100%' }}
          animate={{ x: 0 }}
          exit={{ x: '100%' }}
          transition={{ type: 'spring', damping: 28, stiffness: 280 }}
          className="relative w-full max-w-lg bg-white h-full shadow-pop flex flex-col z-10 border-l border-ink/[0.16]"
        >
          <div className="p-4 border-b border-ink/[0.1] flex items-center justify-between bg-canvas shrink-0">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-ink">Patient Clinical Records</h2>
                <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-wash text-ink font-semibold border border-ink/[0.1]">
                  Chart
                </span>
              </div>
              <p className="text-xs text-neutral-600 mt-0.5">{patient.patient_name} • History & Consultations</p>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-lg hover:bg-wash text-neutral-500 hover:text-ink transition-colors cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="flex border-b border-neutral-200 bg-white px-4 shrink-0">
            <button
              type="button"
              onClick={() => setActiveTab('overview')}
              className={`py-2 px-3 text-xs font-semibold border-b-2 cursor-pointer transition ${
                activeTab === 'overview'
                  ? 'border-brand-600 text-brand-600'
                  : 'border-transparent text-neutral-500 hover:text-neutral-800'
              }`}
            >
              Overview
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('prescriptions')}
              className={`flex items-center gap-1.5 py-2 px-3 text-xs font-semibold border-b-2 cursor-pointer transition ${
                activeTab === 'prescriptions'
                  ? 'border-brand-600 text-brand-600'
                  : 'border-transparent text-neutral-500 hover:text-neutral-800'
              }`}
            >
              <FileText className="w-3.5 h-3.5" />
              <span>Prescriptions ({prescriptions.length})</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('vitals')}
              className={`flex items-center gap-1.5 py-2 px-3 text-xs font-semibold border-b-2 cursor-pointer transition ${
                activeTab === 'vitals'
                  ? 'border-brand-600 text-brand-600'
                  : 'border-transparent text-neutral-500 hover:text-neutral-800'
              }`}
            >
              <Activity className="w-3.5 h-3.5" />
              <span>Vitals History ({vitalsList.length})</span>
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {recordsError && !loadingRecords && (
              <div role="alert" className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">
                {recordsError}
              </div>
            )}
            {loadingRecords ? (
              <div className="py-12 flex flex-col items-center justify-center gap-2 text-neutral-400">
                <Loader2 className="w-5 h-5 animate-spin" />
                <span className="text-xs">Loading chart...</span>
              </div>
            ) : activeTab === 'overview' ? (
              <>
                <div className="p-3.5 rounded-xl bg-white border border-ink/[0.14] shadow-2xs space-y-2">
                  <div className="flex items-center justify-between">
                    <h3 className="text-base font-semibold text-ink">{patient.patient_name}</h3>
                    {bloodGroup && (
                      <span className="text-[11px] font-mono font-semibold px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200">
                        {bloodGroup}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-neutral-600">
                    <span className="flex items-center gap-1 font-mono">
                      <Phone className="w-3 h-3 text-neutral-500" />
                      {patient.patient_phone || 'Not recorded'}
                    </span>
                    <span className="text-neutral-300">•</span>
                    <span className="flex items-center gap-1">
                      <Clock className="w-3 h-3 text-neutral-500" />
                      Today: {formatTime12h(patient.appointment_time)}
                    </span>
                  </div>
                </div>

                <div className="space-y-2">
                  <h4 className="text-[11px] font-mono font-semibold uppercase tracking-wider text-neutral-500">
                    Current Reason for Visit
                  </h4>
                  <div className="p-3 rounded-lg bg-canvas/60 border border-ink/[0.12] text-xs font-semibold text-ink">
                    {patient.chief_complaint || 'General consultation & routine checkup'}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2.5">
                  <div className="p-3 rounded-lg bg-white border border-ink/[0.14] shadow-2xs">
                    <span className="text-[11px] font-mono font-semibold text-neutral-500 uppercase tracking-wider block">
                      Allergies
                    </span>
                    <p className="text-xs font-semibold text-ink mt-1">
                      {allergiesDisplay || 'None known'}
                    </p>
                  </div>
                  <div className="p-3 rounded-lg bg-white border border-ink/[0.14] shadow-2xs">
                    <span className="text-[11px] font-mono font-semibold text-neutral-500 uppercase tracking-wider block">
                      Chronic Illness
                    </span>
                    <p className="text-xs font-semibold text-ink mt-1">
                      {chronicConditionsDisplay || 'None reported'}
                    </p>
                  </div>
                </div>

                {vitalsList.length > 0 && (
                  <div className="space-y-2">
                    <h4 className="text-[11px] font-mono font-semibold uppercase tracking-wider text-neutral-500">
                      Latest Recorded Vitals
                    </h4>
                    <VitalsDisplay vitals={vitalsList[0]} />
                  </div>
                )}

                {patient.diagnosis && (
                  <div className="space-y-1.5">
                    <h4 className="text-[11px] font-mono font-semibold uppercase tracking-wider text-neutral-500 flex items-center gap-1">
                      <FileText className="w-3.5 h-3.5 text-neutral-600" />
                      Recent Clinical Diagnosis
                    </h4>
                    <div className="p-3 rounded-lg bg-amber-500/[0.08] border border-amber-500/25 text-xs text-ink font-medium">
                      {patient.diagnosis}
                    </div>
                  </div>
                )}

                {notes.length > 0 && (
                  <div className="space-y-1.5">
                    <h4 className="text-[11px] font-mono font-semibold uppercase tracking-wider text-neutral-500">
                      Doctor Clinical Notes
                    </h4>
                    <div className="space-y-2">
                      {notes.map((note, index) => (
                        <div
                          key={index}
                          className="p-3 rounded-lg bg-canvas/40 border border-ink/[0.12] text-xs text-ink/90 leading-relaxed font-sans"
                        >
                          {note}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            ) : activeTab === 'prescriptions' ? (
              <div className="space-y-3">
                {prescriptions.length === 0 ? (
                  <div className="text-center py-8 text-xs text-neutral-400">
                    No prescriptions recorded for this patient.
                  </div>
                ) : (
                  prescriptions.map((rx) => (
                    <div
                      key={rx.id}
                      className="p-3.5 rounded-xl border border-neutral-200 bg-white shadow-2xs space-y-2.5"
                    >
                      <div className="flex items-center justify-between">
                        <div>
                          <span className="text-xs font-semibold text-neutral-900 block">
                            {rx.diagnosis || 'Clinical Consultation'}
                          </span>
                          <span className="text-[11px] text-neutral-500">
                            {new Date(rx.created_at).toLocaleDateString(undefined, {
                              day: 'numeric',
                              month: 'short',
                              year: 'numeric',
                            })}
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleDownloadPdf(rx.id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-neutral-100 hover:bg-neutral-200 text-neutral-700 text-xs font-medium transition cursor-pointer"
                        >
                          <Printer className="w-3.5 h-3.5" />
                          <span>PDF</span>
                        </button>
                      </div>

                      <div className="space-y-1 pt-1 border-t border-neutral-100">
                        {rx.items.map((item, i) => (
                          <div key={item.id || i} className="flex items-center justify-between text-xs py-0.5">
                            <span className="font-medium text-neutral-800">
                              {item.medicine_name} ({item.dosage})
                            </span>
                            <span className="font-mono text-[11px] text-neutral-500">
                              {item.frequency} • {item.duration}
                            </span>
                          </div>
                        ))}
                      </div>

                      {rx.clinical_notes && (
                        <div className="text-[11px] text-neutral-600 bg-neutral-50 p-2 rounded">
                          {rx.clinical_notes}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            ) : (
              <div className="space-y-3">
                {vitalsList.length === 0 ? (
                  <div className="text-center py-8 text-xs text-neutral-400">
                    No vitals recorded for this patient.
                  </div>
                ) : (
                  vitalsList.map((v, i) => (
                    <div
                      key={v.id || i}
                      className="p-3.5 rounded-xl border border-neutral-200 bg-white shadow-2xs space-y-2"
                    >
                      <div className="text-[11px] font-semibold text-neutral-500">
                        Recorded on{' '}
                        {new Date(v.recorded_at || v.created_at || '').toLocaleDateString(undefined, {
                          day: 'numeric',
                          month: 'short',
                          year: 'numeric',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </div>
                      <VitalsDisplay vitals={v} />
                      {v.notes && (
                        <div className="text-[11px] text-neutral-600 bg-neutral-50 p-2 rounded">
                          {v.notes}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
