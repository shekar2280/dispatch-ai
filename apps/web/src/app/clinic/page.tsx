'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCalledInPatient } from './_hooks/useCalledInPatient';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Ban,
  AlertTriangle,
  AlertCircle,
  CheckCircle2,
  FileText,
  PhoneCall,
  Save,
  ArrowRight,
  ShieldAlert,
  Loader2,
  Stethoscope,
  Check,
  Coffee,
  X,
  CalendarClock,
  History,
  Activity,
  Pill,
  Plus,
  Trash2,
  Receipt,
  ChevronDown,
} from 'lucide-react';
import { useClinicStore } from './store';
import { ClinicLivePatient, BillItem } from './types';
import {
  useClinicDashboardQuery,
  useClinicBillingCatalogQuery,
  useClinicTimezone,
} from './_hooks/useClinicQueries';
import {
  useSaveDoctorNotesMutation,
  useUpdateAppointmentStatusMutation,
  useRescheduleAppointmentMutation,
} from './_hooks/useClinicMutations';
import { useMoneyFormatter } from './_hooks/useMoneyFormatter';
import { httpClient } from '@/lib/api/httpClient';
import { PatientHistoryDrawer } from './_components/PatientHistoryDrawer';
import { ClinicalModal } from './_components/ClinicalModal';
import { ActionConfirmModal } from './_components/ActionConfirmModal';
import { DashboardSkeleton } from './_components/ClinicSkeletons';
import { formatTime12h } from './schedule/_utils/timeUtils';

interface ClinicExceptionRecord {
  id: string;
  starts_on: string;
  ends_on: string;
  is_closed: boolean;
  note?: string | null;
}

export default function ClinicDashboardPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const orgId = useClinicStore((s) => s.orgId);
  const [calledInId, setCalledInId] = useCalledInPatient(orgId);
  const activeRole = useClinicStore((s) => s.activeRole);
  const timezone = useClinicTimezone(orgId);
  const today = useMemo(
    () =>
      timezone
        ? new Intl.DateTimeFormat('en-CA', {
            timeZone: timezone,
            year: 'numeric',
            month: '2-digit',
            day: '2-digit',
          }).format(new Date())
        : new Date().toISOString().slice(0, 10),
    [timezone],
  );

  const { data: dashboardData, isLoading: isDashboardLoading } = useClinicDashboardQuery(orgId);
  const [hadActivePatient, setHadActivePatient] = useState(false);

  useEffect(() => {
    if (!orgId || typeof window === 'undefined') return;
    try {
      setHadActivePatient(window.sessionStorage.getItem(`dispatch:dashboard:had-active:${orgId}`) === '1');
    } catch {
      setHadActivePatient(false);
    }
  }, [orgId]);

  useEffect(() => {
    if (!orgId || !dashboardData || typeof window === 'undefined') return;
    const hasActive = Boolean(dashboardData.active_patient);
    setHadActivePatient(hasActive);
    try {
      window.sessionStorage.setItem(`dispatch:dashboard:had-active:${orgId}`, hasActive ? '1' : '0');
    } catch {}
  }, [orgId, dashboardData]);
  const { data: exceptionsData } = useQuery({
    queryKey: ['clinic-exceptions', orgId],
    queryFn: () => httpClient.get<ClinicExceptionRecord[]>('/api/v1/org/me/exceptions', { orgId }),
    enabled: Boolean(orgId),
  });

  const todayBlockException = useMemo(
    () =>
      (exceptionsData || []).find(
        (ex) => ex.is_closed && ex.starts_on <= today && ex.ends_on >= today,
      ) || null,
    [exceptionsData, today],
  );
  const isDayBlocked = Boolean(todayBlockException);

  const saveDoctorNotesMutation = useSaveDoctorNotesMutation(orgId);
  const updateAppointmentStatusMutation = useUpdateAppointmentStatusMutation(orgId);
  const rescheduleAppointmentMutation = useRescheduleAppointmentMutation(orgId);

  const { data: catalogData } = useClinicBillingCatalogQuery(orgId);
  const money = useMoneyFormatter();
  const [notes, setNotes] = useState('');
  const [diagnosis, setDiagnosis] = useState('');
  const [prescribedItems, setPrescribedItems] = useState<BillItem[]>([]);
  const [lastSavedNotes, setLastSavedNotes] = useState('');
  const [lastSavedDiagnosis, setLastSavedDiagnosis] = useState('');
  const [lastSavedPrescribedItems, setLastSavedPrescribedItems] = useState<BillItem[]>([]);
  const [selectedCatalogId, setSelectedCatalogId] = useState<string>('');
  const [itemQuantity, setItemQuantity] = useState<number>(1);
  const [historyDrawerPatient, setHistoryDrawerPatient] = useState<ClinicLivePatient | null>(null);
  const [showHistoryPanel, setShowHistoryPanel] = useState(true);

  const [actionConfirm, setActionConfirm] = useState<{
    type: 'complete' | 'cancel' | 'block';
    appointmentId?: string;
    patientName?: string;
  } | null>(null);
  const [clinicalModal, setClinicalModal] = useState<{
    open: boolean;
    appointmentId: string;
    patientName: string;
    tab: 'prescription' | 'vitals';
  } | null>(null);
  const [activeAction, setActiveAction] = useState<{
    id: string;
    action: 'start' | 'complete' | 'cancel' | 'call' | 'block' | 'move_tomorrow';
  } | null>(null);
  const [undoToast, setUndoToast] = useState<{
    appointmentId: string;
    patientName: string;
  } | null>(null);

  const waitingQueue: ClinicLivePatient[] = dashboardData?.waiting_queue || [];
  const calledInMatch = waitingQueue.find((patient) => patient.appointment_id === calledInId);
  const calledInPatient: ClinicLivePatient | null = calledInMatch ? { ...calledInMatch, status: 'in_progress' } : null;
  const activePatient: ClinicLivePatient | null = dashboardData?.active_patient || calledInPatient;
  const nextPatient: ClinicLivePatient | null =
    waitingQueue.find((patient) => patient.appointment_id !== activePatient?.appointment_id) || null;
  const emergencyCallbacks = dashboardData?.emergency_callbacks || [];
  const summary = dashboardData?.summary || {
    total_today: 0,
    completed_count: 0,
    in_room_count: 0,
    waiting_count: 0,
    no_show_count: 0,
    revenue_collected: 0,
    revenue_pending: 0,
  };

  const configuredFee = activePatient?.fee ?? catalogData?.consultation_fee;
  const baseConsultationFee = configuredFee == null ? 0 : Number(configuredFee);
  const prescribedMedicinesTotal = prescribedItems.reduce((acc, item) => acc + (Number(item.amount) || 0), 0);
  const totalCalculatedBill = baseConsultationFee + prescribedMedicinesTotal;

  const initializedAppointment = useRef<string | undefined>(undefined);

  useEffect(() => {
    const appointmentId = activePatient?.appointment_id;
    if (initializedAppointment.current === appointmentId) return;
    initializedAppointment.current = appointmentId;
    if (activePatient) {
      const initialNotes = activePatient.doctor_notes || '';
      const initialDiagnosis = activePatient.diagnosis || '';
      const initialItems: BillItem[] = Array.isArray(activePatient.bill_items) ? activePatient.bill_items : [];
      setNotes(initialNotes);
      setDiagnosis(initialDiagnosis);
      setPrescribedItems(initialItems);
      setLastSavedNotes(initialNotes);
      setLastSavedDiagnosis(initialDiagnosis);
      setLastSavedPrescribedItems(initialItems);
    } else {
      setNotes('');
      setDiagnosis('');
      setPrescribedItems([]);
      setLastSavedNotes('');
      setLastSavedDiagnosis('');
      setLastSavedPrescribedItems([]);
    }
  }, [activePatient]);

  const itemsChanged = JSON.stringify(prescribedItems) !== JSON.stringify(lastSavedPrescribedItems);
  const hasContent = Boolean(notes.trim() || diagnosis.trim() || prescribedItems.length > 0);
  const hasUnsavedChanges =
    (notes.trim() !== lastSavedNotes.trim() ||
      diagnosis.trim() !== lastSavedDiagnosis.trim() ||
      itemsChanged) &&
    hasContent;
  const isNotesSaved = hasContent && !hasUnsavedChanges;

  const syncClinicQueries = () => {
    void queryClient.invalidateQueries({ queryKey: ['clinic-exceptions', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['clinic'] });
    if (orgId && typeof BroadcastChannel !== 'undefined') {
      const channel = new BroadcastChannel('dispatch_clinic_sync');
      channel.postMessage({ type: 'SYNC', orgId, timestamp: Date.now() });
      channel.close();
    }
  };

  const handleToggleDayBlock = async () => {
    if (!orgId) return;
    setActiveAction({ id: 'block-day', action: 'block' });
    try {
      if (todayBlockException) {
        await httpClient.delete(`/api/v1/org/me/exceptions/${todayBlockException.id}`, { orgId });
      } else {
        await httpClient.post(
          '/api/v1/org/me/exceptions',
          {
            starts_on: today,
            ends_on: today,
            is_closed: true,
            note: 'Same-day OPD closure',
          },
          { orgId },
        );
      }
      syncClinicQueries();
    } finally {
      setActiveAction(null);
    }
  };

  const handleAddCatalogItem = () => {
    if (!selectedCatalogId || !catalogData?.billing_catalog) return;
    const found = catalogData.billing_catalog.find((c) => c.id === selectedCatalogId);
    if (!found) return;
    const qty = Math.max(1, Number(itemQuantity) || 1);
    const lineAmount = Number(found.unit_price) * qty;
    const newItem: BillItem = {
      id: `item-${Date.now()}-${Math.random().toString(16).slice(2)}`,
      name: found.name,
      amount: lineAmount,
      category: found.category || 'medicine',
      quantity: qty,
      unit_price: found.unit_price,
    };
    setPrescribedItems((prev) => [...prev, newItem]);
    setSelectedCatalogId('');
    setItemQuantity(1);
  };

  const handleRemovePrescribedItem = (index: number) => {
    setPrescribedItems((prev) => prev.filter((_, i) => i !== index));
  };

  const handleSaveNotes = async () => {
    if (!activePatient) return;
    const cleanNotes = notes.trim();
    const cleanDiagnosis = diagnosis.trim();
    if (!cleanNotes && !cleanDiagnosis && prescribedItems.length === 0) return;
    try {
      await saveDoctorNotesMutation.mutateAsync({
        appointmentId: activePatient.appointment_id,
        doctorNotes: cleanNotes,
        recentDiagnosis: cleanDiagnosis,
        billItems: prescribedItems,
        fee: totalCalculatedBill,
      });
      setLastSavedNotes(cleanNotes);
      setLastSavedDiagnosis(cleanDiagnosis);
      setLastSavedPrescribedItems(prescribedItems);
    } catch {}
  };

  const handleStartConsultation = () => {
    if (activePatient) setCalledInId(activePatient.appointment_id);
  };

  const handleCallInPatient = (appointmentId: string) => {
    setCalledInId(appointmentId);
  };

  const handleMoveTomorrow = async () => {
    if (!activePatient) return;
    const apptId = activePatient.appointment_id;
    setActiveAction({ id: apptId, action: 'move_tomorrow' });
    try {
      if (notes.trim() || diagnosis.trim() || prescribedItems.length > 0) {
        try {
          await saveDoctorNotesMutation.mutateAsync({
            appointmentId: apptId,
            doctorNotes: notes.trim(),
            recentDiagnosis: diagnosis.trim(),
            billItems: prescribedItems,
            fee: totalCalculatedBill,
          });
        } catch {}
      }
      const tomorrow = new Date();
      tomorrow.setDate(tomorrow.getDate() + 1);
      const new_date = tomorrow.toISOString().slice(0, 10);
      try {
        await rescheduleAppointmentMutation.mutateAsync({
          appointmentId: apptId,
          new_date,
          new_time: activePatient.appointment_time,
        });
      } catch {}
      router.push('/clinic/schedule');
    } finally {
      setActiveAction(null);
    }
  };

  const executeConfirmAction = async () => {
    if (!actionConfirm) return;
    if (actionConfirm.type === 'block') {
      await handleToggleDayBlock();
      setActionConfirm(null);
      return;
    }
    if (actionConfirm.type === 'complete' && activePatient) {
      const patientId = activePatient.appointment_id;
      const patientName = activePatient.patient_name;
      setActiveAction({ id: patientId, action: 'complete' });
      try {
        const cleanNotes = notes.trim();
        const cleanDiagnosis = diagnosis.trim();
        if (cleanNotes || cleanDiagnosis || prescribedItems.length > 0) {
          await saveDoctorNotesMutation.mutateAsync({
            appointmentId: patientId,
            doctorNotes: cleanNotes,
            recentDiagnosis: cleanDiagnosis,
            billItems: prescribedItems,
            fee: totalCalculatedBill,
          });
          setLastSavedNotes(cleanNotes);
          setLastSavedDiagnosis(cleanDiagnosis);
          setLastSavedPrescribedItems(prescribedItems);
        }
        await updateAppointmentStatusMutation.mutateAsync({
          appointmentId: patientId,
          status: 'completed',
        });
        setCalledInId(nextPatient ? nextPatient.appointment_id : null);
        setUndoToast({ appointmentId: patientId, patientName });
      } finally {
        setActiveAction(null);
        setActionConfirm(null);
      }
    } else if (actionConfirm.type === 'cancel' && actionConfirm.appointmentId) {
      const apptId = actionConfirm.appointmentId;
      setActiveAction({ id: apptId, action: 'cancel' });
      try {
        await updateAppointmentStatusMutation.mutateAsync({
          appointmentId: apptId,
          status: 'cancelled',
        });
      } finally {
        setActiveAction(null);
        setActionConfirm(null);
      }
    }
  };

  const allergiesText = activePatient
    ? Array.isArray(activePatient.allergies)
      ? activePatient.allergies.filter(Boolean).join(', ')
      : activePatient.allergies && activePatient.allergies !== 'N/A' && activePatient.allergies !== 'None'
        ? String(activePatient.allergies).trim()
        : ''
    : '';

  const chronicText = activePatient
    ? Array.isArray(activePatient.chronic_conditions)
      ? activePatient.chronic_conditions.filter(Boolean).join(', ')
      : activePatient.chronic_conditions &&
          activePatient.chronic_conditions !== 'N/A' &&
          activePatient.chronic_conditions !== 'None'
        ? String(activePatient.chronic_conditions).trim()
        : ''
    : '';

  if (isDashboardLoading && !dashboardData) {
    return <DashboardSkeleton variant={hadActivePatient ? 'active' : 'neutral'} />;
  }

  return (
    <div className="min-h-full flex flex-col gap-4 font-sans text-neutral-900 pb-10">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
        <div>
          <h1 className="ds-page-title">Consultation Desk</h1>
          <p className="ds-page-sub">
            Active patient chamber, clinical notes, vitals, and next-in-line handoff
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start sm:self-center">
          <button
            type="button"
            onClick={() => {
              if (isDayBlocked) {
                void handleToggleDayBlock();
              } else {
                setActionConfirm({ type: 'block' });
              }
            }}
            disabled={activeAction?.action === 'block'}
            className={`ds-btn ds-btn-sm h-9 ${
              isDayBlocked
                ? 'ds-btn-danger'
                : 'border border-rose-200 bg-white text-rose-700 shadow-xs hover:bg-rose-50'
            }`}
          >
            {activeAction?.action === 'block' ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Ban className="w-3.5 h-3.5" />
            )}
            <span>{isDayBlocked ? 'Resume OPD' : 'Block Remainder of Day'}</span>
          </button>
        </div>
      </div>

      <section
        aria-label="OPD status"
        className="flex flex-col gap-2 border-b border-line pb-3.5 sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-neutral-600">
          <span className="inline-flex items-center gap-1.5 tabular-nums">
            <span className="h-2 w-2 rounded-full bg-emerald-500" />
            Seen <strong className="font-semibold text-neutral-950">{summary.completed_count}</strong>
            <span className="text-neutral-400">/ {summary.total_today}</span>
          </span>
          <span className="inline-flex items-center gap-1.5 tabular-nums">
            <span className="h-2 w-2 rounded-full bg-amber-500" />
            Waiting <strong className="font-semibold text-neutral-950">{summary.waiting_count}</strong>
          </span>
        </div>

        <div className="flex items-center gap-3 text-xs">
          {nextPatient ? (
            <>
              <span className="text-neutral-500">
                Next up:{' '}
                <strong className="font-semibold text-neutral-950">{nextPatient.patient_name}</strong>
                {nextPatient.age && <span className="text-neutral-400"> · {nextPatient.age}</span>}
              </span>
              {activeRole === 'doctor' && !activePatient && (
                <button
                  type="button"
                  disabled={activeAction?.id === nextPatient.appointment_id}
                  onClick={() => handleCallInPatient(nextPatient.appointment_id)}
                  className="ds-btn ds-btn-sm ds-btn-primary h-7.5 px-3 text-[11px]"
                >
                  {activeAction?.id === nextPatient.appointment_id && activeAction.action === 'call' ? (
                    <Loader2 className="w-3 h-3 animate-spin" />
                  ) : null}
                  <span>Call In</span>
                  <ArrowRight className="w-3 h-3" />
                </button>
              )}
            </>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-neutral-400">
              <Coffee className="w-3.5 h-3.5" />
              No patients waiting
            </span>
          )}
        </div>
      </section>

      {isDayBlocked && (
        <div role="alert" className="ds-banner ds-banner-error items-center justify-between">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>
              OPD is closed for the rest of today. New bookings are blocked and callers are notified.
            </span>
          </div>
          <button
            type="button"
            onClick={() => void handleToggleDayBlock()}
            disabled={activeAction?.action === 'block'}
            className="ds-btn ds-btn-sm ds-btn-secondary h-8 shrink-0"
          >
            Reopen OPD
          </button>
        </div>
      )}

      {emergencyCallbacks.length > 0 && (
        <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-rose-900 flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-rose-600" />
              <span>Urgent Emergency Escalations ({emergencyCallbacks.length})</span>
            </h2>
            <span className="text-[11px] font-semibold text-rose-700">Immediate Callback</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {emergencyCallbacks.map((callback) => (
              <div
                key={callback.session_id}
                className="p-3.5 rounded-xl bg-white border border-rose-100 flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-neutral-900">{callback.caller_phone}</span>
                    <span className="text-[11px] text-neutral-400">{callback.call_time}</span>
                  </div>
                  <p className="mt-0.5 text-xs text-neutral-600 truncate">{callback.emergency_reason}</p>
                </div>
                <a href={`tel:${callback.caller_phone}`} className="ds-btn ds-btn-sm ds-btn-danger shrink-0">
                  <PhoneCall className="w-3.5 h-3.5" />
                  <span>Call</span>
                </a>
              </div>
            ))}
          </div>
        </div>
      )}

      {activePatient ? (
        <div className="ds-card overflow-hidden">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 border-b border-line px-5 py-4 bg-neutral-50/50">
            <div className="min-w-0 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="font-display text-lg font-bold text-ink tracking-[-0.02em]">
                  {activePatient.patient_name}
                </h2>
                <span className="text-xs text-neutral-500">
                  {activePatient.age || 'Age --'} · {activePatient.gender || 'Gender --'}
                </span>
                {activePatient.blood_group && activePatient.blood_group !== 'N/A' && (
                  <span className="font-mono text-[11px] font-semibold text-rose-700 bg-rose-50 border border-rose-200 px-1.5 py-0.5 rounded">
                    {activePatient.blood_group}
                  </span>
                )}
                {allergiesText && (
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-rose-800 bg-rose-50 border border-rose-200 px-2 py-0.5 rounded-full">
                    <AlertCircle className="w-3 h-3 text-rose-600 shrink-0" />
                    Allergy: {allergiesText}
                  </span>
                )}
                {chronicText && (
                  <span className="text-[11px] font-medium text-amber-800 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-full">
                    {chronicText}
                  </span>
                )}
              </div>
              <p className="text-xs text-neutral-500">
                Reason for visit:{' '}
                <strong className="font-semibold text-neutral-900">
                  {activePatient.chief_complaint || 'General routine consultation'}
                </strong>
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 shrink-0">
              {activeRole === 'doctor' ? (
                <>
                  {activePatient.status !== 'in_progress' && activePatient.status !== 'completed' && (
                    <button
                      type="button"
                      onClick={handleStartConsultation}
                      disabled={activeAction?.id === activePatient.appointment_id}
                      className="ds-btn ds-btn-sm ds-btn-primary h-8"
                    >
                      {activeAction?.id === activePatient.appointment_id && activeAction.action === 'start' ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Stethoscope className="w-3.5 h-3.5" />
                      )}
                      <span>Start Consult</span>
                    </button>
                  )}

                  {activePatient.status === 'in_progress' && (
                    <>
                      <button
                        type="button"
                        onClick={() =>
                          setClinicalModal({
                            open: true,
                            appointmentId: activePatient.appointment_id,
                            patientName: activePatient.patient_name,
                            tab: 'vitals',
                          })
                        }
                        className="ds-btn ds-btn-sm ds-btn-secondary h-8"
                      >
                        <Activity className="w-3.5 h-3.5 text-neutral-500" />
                        <span>Vitals &amp; Rx</span>
                      </button>

                      <button
                        type="button"
                        onClick={handleMoveTomorrow}
                        disabled={Boolean(activeAction)}
                        className="ds-btn ds-btn-sm ds-btn-secondary h-8"
                        title="Reschedule to tomorrow"
                      >
                        {activeAction?.id === activePatient.appointment_id &&
                        activeAction.action === 'move_tomorrow' ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <CalendarClock className="w-3.5 h-3.5 text-neutral-500" />
                        )}
                        <span>Tomorrow</span>
                      </button>

                      <button
                        type="button"
                        onClick={() =>
                          setActionConfirm({
                            type: 'complete',
                            appointmentId: activePatient.appointment_id,
                            patientName: activePatient.patient_name,
                          })
                        }
                        disabled={Boolean(activeAction)}
                        className="ds-btn ds-btn-sm ds-btn-primary h-8"
                      >
                        {activeAction?.id === activePatient.appointment_id && activeAction.action === 'complete' ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <CheckCircle2 className="w-3.5 h-3.5" />
                        )}
                        <span>{nextPatient ? 'End & Call Next' : 'End Consult'}</span>
                      </button>
                    </>
                  )}
                </>
              ) : (
                <span className="rounded-lg border border-neutral-200 bg-white px-2.5 py-1 text-xs font-medium text-neutral-600">
                  Doctor in Chamber
                </span>
              )}

              <button
                type="button"
                onClick={() => setShowHistoryPanel(!showHistoryPanel)}
                className="ds-btn ds-btn-sm ds-btn-ghost h-8 text-neutral-600"
              >
                <History className="w-3.5 h-3.5" />
                <span>{showHistoryPanel ? 'Hide History' : 'History'}</span>
              </button>
            </div>
          </div>

          <div className={`grid grid-cols-1 ${showHistoryPanel ? 'lg:grid-cols-12' : ''} divide-y lg:divide-y-0 lg:divide-x divide-line`}>
            <div className={`${showHistoryPanel ? 'lg:col-span-7' : ''} p-5 space-y-4`}>
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-neutral-400">
                  Clinical Notes &amp; Prescription
                </h3>
                {hasUnsavedChanges && (
                  <span className="text-[11px] font-semibold text-amber-700">Unsaved changes</span>
                )}
              </div>

              <div className="space-y-3">
                <input
                  type="text"
                  value={diagnosis}
                  onChange={(e) => setDiagnosis(e.target.value)}
                  placeholder="Diagnosis or main symptoms (e.g. Viral Fever, Acute Pharyngitis)..."
                  className="ds-input h-10"
                />

                <textarea
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Clinical observations, vitals summary, dosages, or follow-up advice..."
                  rows={4}
                  className="ds-input h-auto min-h-[100px] resize-none py-2.5 leading-relaxed"
                />
              </div>

              <div className="space-y-2.5 pt-1">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-neutral-800">
                    <Pill className="w-3.5 h-3.5 text-neutral-500" />
                    Medicines &amp; Services
                  </span>
                  <span className="text-[11px] font-mono text-neutral-500 tabular-nums">
                    {prescribedItems.length} {prescribedItems.length === 1 ? 'item' : 'items'} ·{' '}
                    {money(prescribedMedicinesTotal)}
                  </span>
                </div>

                <div className="grid grid-cols-[1fr_64px_auto] gap-2 items-center">
                  <div className="relative">
                    <select
                      value={selectedCatalogId}
                      onChange={(e) => setSelectedCatalogId(e.target.value)}
                      className="ds-input h-9 w-full appearance-none pr-8 text-xs"
                    >
                      <option value="">Select medicine or service…</option>
                      {catalogData?.billing_catalog?.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name} ({money(item.unit_price)})
                        </option>
                      ))}
                    </select>
                    <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
                  </div>
                  <input
                    type="number"
                    min={1}
                    value={itemQuantity}
                    onChange={(e) => setItemQuantity(Math.max(1, parseInt(e.target.value) || 1))}
                    className="ds-input h-9 text-center text-xs"
                    aria-label="Quantity"
                  />
                  <button
                    type="button"
                    onClick={handleAddCatalogItem}
                    disabled={!selectedCatalogId}
                    className="ds-btn ds-btn-sm ds-btn-secondary h-9"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add</span>
                  </button>
                </div>

                {prescribedItems.length > 0 && (
                  <div className="divide-y divide-neutral-100 border-t border-neutral-100">
                    {prescribedItems.map((item, index) => (
                      <div key={item.id || index} className="py-2 flex items-center justify-between gap-3 text-xs">
                        <div className="min-w-0">
                          <p className="font-medium text-neutral-900 truncate">{item.name}</p>
                          <p className="text-[11px] text-neutral-400 font-mono">
                            {item.quantity} × {money(item.unit_price || item.amount / (item.quantity || 1))}
                          </p>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <span className="font-mono font-semibold text-neutral-900">
                            {money(item.amount)}
                          </span>
                          <button
                            type="button"
                            onClick={() => handleRemovePrescribedItem(index)}
                            className="ds-icon-btn h-7 w-7 text-neutral-400 hover:text-rose-600"
                            title="Remove item"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
                <div className="flex items-center gap-2 text-xs text-neutral-500 tabular-nums">
                  <Receipt className="w-3.5 h-3.5 text-neutral-400" />
                  <span>
                    Consult {money(baseConsultationFee)} + Items {money(prescribedMedicinesTotal)} ={' '}
                    <strong className="font-semibold text-neutral-950">
                      {money(totalCalculatedBill)}
                    </strong>
                  </span>
                </div>

                {saveDoctorNotesMutation.isPending ? (
                  <span className="ds-btn ds-btn-sm ds-btn-ink h-8">
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    Saving…
                  </span>
                ) : isNotesSaved ? (
                  <span className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 h-8 text-xs font-semibold text-emerald-800">
                    <Check className="w-3.5 h-3.5 text-emerald-600" />
                    Saved
                  </span>
                ) : (
                  <button
                    type="button"
                    disabled={!hasContent}
                    onClick={handleSaveNotes}
                    className="ds-btn ds-btn-sm ds-btn-primary h-8"
                  >
                    <Save className="w-3.5 h-3.5" />
                    <span>Save Notes</span>
                  </button>
                )}
              </div>
            </div>

            {showHistoryPanel && (
              <div className="lg:col-span-5 p-5 space-y-3 bg-neutral-50/30">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-neutral-400">
                    Previous Visits
                  </h3>
                  <div className="flex items-center gap-2">
                    {activePatient.previous_visits && activePatient.previous_visits.length > 0 && (
                      <span className="text-[11px] font-mono text-neutral-500">
                        {activePatient.previous_visits.length} visits
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => setHistoryDrawerPatient(activePatient)}
                      className="text-[11px] font-semibold text-neutral-600 hover:text-neutral-950 underline"
                    >
                      Full chart
                    </button>
                  </div>
                </div>

                <div className="divide-y divide-neutral-100 max-h-[380px] overflow-y-auto pr-1">
                  {activePatient.previous_visits && activePatient.previous_visits.length > 0 ? (
                    activePatient.previous_visits.map((visit) => (
                      <div key={visit.appointment_id} className="py-3 first:pt-0 space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-semibold text-neutral-900">{visit.date}</span>
                        </div>
                        {visit.diagnosis && (
                          <p className="text-xs font-medium text-neutral-800">{visit.diagnosis}</p>
                        )}
                        {visit.chief_complaint && !visit.diagnosis && (
                          <p className="text-xs text-neutral-600">{visit.chief_complaint}</p>
                        )}
                        {visit.doctor_notes && (
                          <p className="text-[11px] text-neutral-500 leading-relaxed">{visit.doctor_notes}</p>
                        )}
                      </div>
                    ))
                  ) : (
                    <div className="py-10 text-center">
                      <p className="text-xs font-semibold text-neutral-800">First Visit</p>
                      <p className="mt-0.5 text-[11px] text-neutral-400">
                        No previous visits recorded for this patient.
                      </p>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="ds-card overflow-hidden">
          {nextPatient ? (
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-6">
              <div className="flex items-start gap-4 min-w-0">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-700">
                  <Stethoscope className="w-5 h-5" />
                </div>
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 border border-amber-200 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                      <span className="h-1.5 w-1.5 rounded-full bg-amber-500 animate-pulse" />
                      Waiting Outside
                    </span>
                    <span className="text-xs text-neutral-400 tabular-nums">{formatTime12h(nextPatient.appointment_time)}</span>
                  </div>
                  <h2 className="font-display text-lg font-bold text-ink truncate">
                    {nextPatient.patient_name}
                    {nextPatient.age ? (
                      <span className="ml-2 text-xs font-normal text-neutral-500">· {nextPatient.age}</span>
                    ) : null}
                  </h2>
                  <p className="text-xs text-neutral-500">
                    Reason for visit:{' '}
                    <strong className="font-medium text-neutral-800">
                      {nextPatient.chief_complaint || 'General routine consultation'}
                    </strong>
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <Link href="/clinic/schedule" className="ds-btn ds-btn-sm ds-btn-secondary h-9">
                  Schedule
                </Link>
                <button
                  type="button"
                  disabled={activeAction?.id === nextPatient.appointment_id}
                  onClick={() => handleCallInPatient(nextPatient.appointment_id)}
                  className="ds-btn ds-btn-sm ds-btn-primary h-9"
                >
                  {activeAction?.id === nextPatient.appointment_id && activeAction.action === 'call' ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : null}
                  <span>Call In</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ) : (
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 px-6 py-8">
              <div className="flex items-start gap-4">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-neutral-100 border border-neutral-200 text-neutral-700">
                  <Stethoscope className="w-5 h-5" />
                </div>
                <div className="space-y-1">
                  <h2 className="font-display text-base font-semibold text-ink">
                    {summary.total_today === 0
                      ? 'No appointments scheduled today'
                      : summary.completed_count >= summary.total_today
                        ? 'All consultations completed'
                        : 'Chamber is Ready'}
                  </h2>
                  <p className="text-xs text-neutral-500 max-w-md">
                    {summary.total_today === 0
                      ? 'Walk-ins and voice-booked visits will appear here once checked in at reception.'
                      : summary.completed_count >= summary.total_today
                        ? `All ${summary.total_today} scheduled ${summary.total_today === 1 ? 'visit has' : 'visits have'} been seen today.`
                        : `${summary.total_today - summary.completed_count} ${
                            summary.total_today - summary.completed_count === 1 ? 'appointment' : 'appointments'
                          } scheduled today — waiting for front-desk check-in.`}
                  </p>
                </div>
              </div>

              <Link href="/clinic/schedule" className="ds-btn ds-btn-sm ds-btn-secondary h-9 shrink-0 self-start sm:self-center">
                <span>View Today&apos;s Schedule</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          )}
        </div>
      )}

      <PatientHistoryDrawer
        isOpen={Boolean(historyDrawerPatient)}
        onClose={() => setHistoryDrawerPatient(null)}
        patient={historyDrawerPatient}
        orgId={orgId || undefined}
      />

      {clinicalModal?.open && clinicalModal.appointmentId && (
        <ClinicalModal
          isOpen={clinicalModal.open}
          onClose={() => setClinicalModal(null)}
          appointmentId={clinicalModal.appointmentId}
          patientName={clinicalModal.patientName}
          orgId={orgId || undefined}
          initialTab={clinicalModal.tab}
        />
      )}

      <ActionConfirmModal
        isOpen={Boolean(actionConfirm)}
        title={
          actionConfirm?.type === 'complete'
            ? 'Complete Consultation'
            : actionConfirm?.type === 'cancel'
              ? 'Cancel Appointment'
              : 'Block Remainder of Day'
        }
        description={
          actionConfirm?.type === 'complete'
            ? `Complete the consultation for ${actionConfirm.patientName || 'this patient'}? Clinical notes will be saved, and the next patient will be called.`
            : actionConfirm?.type === 'cancel'
              ? `Are you sure you want to cancel the appointment for ${actionConfirm?.patientName || 'this patient'}?`
              : 'Close OPD for the rest of today? The voice agent will immediately inform incoming callers that OPD is closed today.'
        }
        confirmLabel={
          actionConfirm?.type === 'complete'
            ? 'Complete & Call Next'
            : actionConfirm?.type === 'cancel'
              ? 'Yes, Cancel Visit'
              : 'Block OPD Today'
        }
        variant={actionConfirm?.type === 'complete' ? 'emerald' : 'rose'}
        isSubmitting={Boolean(activeAction)}
        onConfirm={executeConfirmAction}
        onClose={() => setActionConfirm(null)}
      />

      {undoToast && (
        <div
          role="status"
          className="fixed bottom-24 lg:bottom-6 left-1/2 -translate-x-1/2 z-[70] max-w-[calc(100vw-1.5rem)] bg-ink text-white px-4 py-3 rounded-2xl shadow-pop border border-white/10 flex items-center gap-3 animate-rise text-[13px]"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            <span className="font-medium">
              Consultation completed for <strong className="text-white">{undoToast.patientName}</strong>
            </span>
          </div>
          <button
            type="button"
            onClick={() => setUndoToast(null)}
            className="text-neutral-400 hover:text-white transition-colors cursor-pointer ml-1"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}
