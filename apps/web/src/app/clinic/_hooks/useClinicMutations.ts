import { useClinicStore } from "../store";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { httpClient } from "@/lib/api/httpClient";
import { clinicLocalDateTime, parseTimeToHHmm } from "@/lib/clinic-time";
import { clinicQueryKeys } from "./useClinicQueries";
import { AppointmentItem, ClinicRevenueResponse, ClinicLiveDashboardData, BillItem } from "../types";

interface WalkInPayload {
  gender?: string;
  blood_group?: string;
  address?: string;
  reported_age?: number;
  age_unit?: "years" | "months";
  dob?: string;
  patient_id?: string;
  doctor_id?: string;
  patient_name: string;
  patient_phone: string;
  appointment_date: string;
  chief_complaint?: string;
  fee?: number;
  is_walkin: boolean;
  appointment_time?: string;
  is_arrived?: boolean;
  payment_status?: string;
  payment_method?: string;
  custom_fields?: Record<string, any>;
}

interface ScheduledBookingPayload {
  dob?: string;
  reported_age?: number;
  age_unit?: "years" | "months";
  patient_id?: string;
  doctor_id?: string;
  previous_visit_id?: string;
  patient_name: string;
  patient_phone: string;
  appointment_date: string;
  appointment_time: string;
  chief_complaint?: string;
  fee?: number;
  custom_fields?: Record<string, any>;
}

interface ScheduledBookingWirePayload {
  patient_id?: string;
  doctor_id?: string;
  dob?: string;
  gender?: string;
  patient_name: string;
  patient_phone: string;
  scheduled_at: string;
  chief_complaint?: string;
  notes?: string;
}

interface UpdateStatusPayload {
  appointmentId: string;
  status: AppointmentItem["status"];
}

interface CollectFeePayload {
  idempotencyKey?: string;
  adjustmentReason?: string;
  appointmentId: string;
  paymentMethod?: "UPI" | "Cash" | string;
  paymentStatus?: "paid" | "pending";
  fee?: number;
  billItems?: BillItem[];
  amountReceived?: number;
  reference?: string;
}

interface DoctorNotesPayload {
  appointmentId: string;
  doctorNotes: string;
  recentDiagnosis?: string;
  billItems?: BillItem[];
  fee?: number;
}

function notifyClinicSync() {
  const orgId = useClinicStore.getState().orgId;
  if (typeof window !== "undefined" && "BroadcastChannel" in window) {
    try {
      const channel = new BroadcastChannel("dispatch_clinic_sync");
      channel.postMessage({ type: "SYNC", orgId, timestamp: Date.now() });
      channel.close();
    } catch {}
  }
}

export function useAddWalkInMutation(orgId?: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: WalkInPayload) =>
      httpClient.post("/api/v1/appointments/walkin", payload, { orgId }),
    onSuccess: (_, variables) => {
      const opts = { cancelRefetch: false };
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.dashboard(orgId) }, opts);
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.slots(orgId, variables.appointment_date) }, opts);
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.appointments(orgId) }, opts);
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.revenue(orgId) }, opts);
      queryClient.invalidateQueries({ queryKey: ["clinic", "billing", orgId] }, opts);
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.queue(orgId) }, opts);
    },
  });
}
export function useBookAppointmentMutation(orgId?: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: ScheduledBookingPayload) => {
      const scheduled_at = clinicLocalDateTime(payload.appointment_date, payload.appointment_time);
      const wire: ScheduledBookingWirePayload = {
        patient_id: payload.patient_id,
        doctor_id: payload.doctor_id,
        dob: payload.dob,
        patient_name: payload.patient_name,
        patient_phone: payload.patient_phone,
        scheduled_at,
        chief_complaint: payload.chief_complaint,
      };
      return httpClient.post('/api/v1/appointments/book', wire, { orgId });
    },
    onSuccess: (_, variables) => {
      const opts = { cancelRefetch: false };
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.dashboard(orgId) }, opts);
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.slots(orgId, variables.appointment_date) }, opts);
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.appointments(orgId) }, opts);
    },
  });
}

export function useUpdateAppointmentStatusMutation(orgId?: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ appointmentId, status }: UpdateStatusPayload) => {
      if (status === 'completed') return httpClient.post(`/api/v1/appointments/${appointmentId}/complete`, {}, { orgId });
      if (status === 'cancelled') return httpClient.post(`/api/v1/appointments/${appointmentId}/cancel`, {}, { orgId });
      if (status === 'arrived') return httpClient.post(`/api/v1/appointments/${appointmentId}/arrive`, {}, { orgId });
      if (status === 'no_show') return httpClient.post(`/api/v1/appointments/${appointmentId}/no-show`, {}, { orgId });
      return Promise.reject(new Error(`Unsupported appointment status change: ${status}`));
    },
    onMutate: async ({ appointmentId, status }: UpdateStatusPayload) => {
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });

      const prevAppointments = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.appointments(orgId));
      const prevQueue = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.queue(orgId));
      const prevDashboard = queryClient.getQueryData<ClinicLiveDashboardData>(clinicQueryKeys.dashboard(orgId));

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.appointments(orgId),
        (old = []) =>
          old.map((item) =>
            item.id === appointmentId ? { ...item, status } : item
          )
      );

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.queue(orgId),
        (old = []) =>
          old.map((item) =>
            item.id === appointmentId ? { ...item, status } : item
          )
      );

      if (prevDashboard) {
        queryClient.setQueryData<ClinicLiveDashboardData>(
          clinicQueryKeys.dashboard(orgId),
          (old) => {
            if (!old) return old;
            const updatedWaiting = old.waiting_queue.map((item) =>
              item.appointment_id === appointmentId ? { ...item, status } : item
            );
            let updatedActive = old.active_patient;
            if (status === 'in_progress') {
              const match = old.waiting_queue.find((item) => item.appointment_id === appointmentId);
              if (match) {
                updatedActive = { ...match, status: 'in_progress' };
              }
            } else if (status === 'completed' || status === 'cancelled') {
              if (old.active_patient?.appointment_id === appointmentId) {
                updatedActive = null;
              }
            }
            return {
              ...old,
              active_patient: updatedActive,
              waiting_queue: updatedWaiting,
            };
          }
        );
      }

      return { prevAppointments, prevQueue, prevDashboard };
    },
    onError: (_err, _vars, context) => {
      if (context?.prevAppointments) {
        queryClient.setQueryData(clinicQueryKeys.appointments(orgId), context.prevAppointments);
      }
      if (context?.prevQueue) {
        queryClient.setQueryData(clinicQueryKeys.queue(orgId), context.prevQueue);
      }
      if (context?.prevDashboard) {
        queryClient.setQueryData(clinicQueryKeys.dashboard(orgId), context.prevDashboard);
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
    },
  });
}

export function useCollectClinicFeeMutation(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({appointmentId, paymentMethod, paymentStatus, fee, billItems, amountReceived, reference, idempotencyKey, adjustmentReason}: CollectFeePayload) =>
      httpClient.patch(`/api/v1/appointments/${appointmentId}/collect-fee`, {
        payment_method: paymentMethod, payment_status: paymentStatus, fee, bill_items: billItems,
        amount_received: amountReceived, reference, idempotency_key: idempotencyKey || crypto.randomUUID(), adjustment_reason: adjustmentReason,
      }, {orgId}),
    onSettled: () => {
      queryClient.invalidateQueries({queryKey: ['clinic']});
      queryClient.invalidateQueries({ queryKey: ["clinic", "billing", orgId] });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      notifyClinicSync();
    },
  });
}

export function useSaveDoctorNotesMutation(orgId?: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      appointmentId,
      doctorNotes,
      recentDiagnosis,
      billItems,
      fee,
    }: DoctorNotesPayload) =>
      httpClient.patch(
        `/api/v1/appointments/${appointmentId}/notes`,
        {
          doctor_notes: doctorNotes,
          bill_items: billItems,
          fee,
        },
        { orgId },
      ),
    onMutate: async ({ appointmentId, doctorNotes, billItems, fee }) => {
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });

      const prevAppointments = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.appointments(orgId));
      const prevDashboard = queryClient.getQueryData<ClinicLiveDashboardData>(clinicQueryKeys.dashboard(orgId));

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.appointments(orgId),
        (old = []) =>
          old.map((item) =>
            item.id === appointmentId
              ? {
                  ...item,
                  doctor_notes: doctorNotes,
                  bill_items: billItems !== undefined ? billItems : item.bill_items,
                  fee: fee !== undefined ? fee : item.fee,
                }
              : item
          )
      );

      if (prevDashboard) {
        queryClient.setQueryData<ClinicLiveDashboardData>(
          clinicQueryKeys.dashboard(orgId),
          (old) => {
            if (!old) return old;
            return {
              ...old,
              active_patient:
                old.active_patient?.appointment_id === appointmentId
                  ? {
                      ...old.active_patient,
                      doctor_notes: doctorNotes,
                    }
                  : old.active_patient,
            };
          }
        );
      }

      return { prevAppointments, prevDashboard };
    },
    onError: (_err, _vars, context) => {
      if (context?.prevAppointments) {
        queryClient.setQueryData(clinicQueryKeys.appointments(orgId), context.prevAppointments);
      }
      if (context?.prevDashboard) {
        queryClient.setQueryData(clinicQueryKeys.dashboard(orgId), context.prevDashboard);
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["clinic", "billing", orgId] });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      notifyClinicSync();
    },
  });
}

export function useSavePatientEhrNoteMutation(orgId?: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ patientId, note }: { patientId: string; note: string }) =>
      httpClient.post(
        `/api/v1/appointments/patients/${patientId}/notes`,
        { note },
        { orgId },
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: clinicQueryKeys.patients(orgId),
      });
      queryClient.invalidateQueries({
        queryKey: clinicQueryKeys.dashboard(orgId),
      });
    },
  });
}

export function useArriveAppointmentMutation(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (param: string | { appointmentId: string; data?: { doctor_id?: string; patient_phone?: string; reported_age?: number; age_unit?: "years" | "months"; patient_name?: string; dob?: string; gender?: string; blood_group?: string; address?: string; chief_complaint?: string; custom_fields?: Record<string, any>; payment_status?: string; payment_method?: string; fee?: number; bill_items?: BillItem[] } }) => {
      const appointmentId = typeof param === 'string' ? param : param.appointmentId;
      const body = typeof param === 'object' && param.data ? param.data : {};
      return httpClient.post(`/api/v1/appointments/${appointmentId}/arrive`, body, { orgId });
    },
    onMutate: async (param) => {
      const appointmentId = typeof param === 'string' ? param : param.appointmentId;
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
      const prevAppointments = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.appointments(orgId));

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.appointments(orgId),
        (old = []) =>
          old.map((item) =>
            item.id === appointmentId
              ? {
                  ...item,
                  status: 'arrived' as const,
                  patient_name:
                    typeof param === 'object' && param.data?.patient_name
                      ? param.data.patient_name
                      : item.patient_name,
                  arrived_at: item.arrived_at || new Date().toISOString(),
                  payment_status:
                    typeof param === 'object' && param.data?.payment_status
                      ? (param.data.payment_status as any)
                      : item.payment_status,
                  payment_method:
                    typeof param === 'object' && param.data?.payment_method
                      ? param.data.payment_method
                      : item.payment_method,
                  fee:
                    typeof param === 'object' && param.data?.fee !== undefined
                      ? param.data.fee
                      : item.fee,
                  bill_items:
                    typeof param === 'object' && param.data?.bill_items !== undefined
                      ? param.data.bill_items
                      : item.bill_items,
                  chief_complaint:
                    typeof param === 'object' && param.data?.chief_complaint
                      ? param.data.chief_complaint
                      : item.chief_complaint,
                }
              : item
          )
      );

      return { prevAppointments };
    },
    onError: (_err, _param, context) => {
      if (context?.prevAppointments) {
        queryClient.setQueryData(clinicQueryKeys.appointments(orgId), context.prevAppointments);
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
    },
  });
}

export function useCompleteConsultationMutation(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (appointmentId: string) =>
      httpClient.post(`/api/v1/appointments/${appointmentId}/complete`, {}, { orgId }),
    onMutate: async (appointmentId: string) => {
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });

      const prevAppointments = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.appointments(orgId));
      const prevQueue = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.queue(orgId));
      const prevDashboard = queryClient.getQueryData<ClinicLiveDashboardData>(clinicQueryKeys.dashboard(orgId));

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.appointments(orgId),
        (old = []) =>
          old.map((item) =>
            item.id === appointmentId
              ? { ...item, status: 'completed' as const }
              : item
          )
      );

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.queue(orgId),
        (old = []) =>
          old.map((item) =>
            item.id === appointmentId
              ? { ...item, status: 'completed' as const }
              : item
          )
      );

      if (prevDashboard) {
        queryClient.setQueryData<ClinicLiveDashboardData>(
          clinicQueryKeys.dashboard(orgId),
          (old) => {
            if (!old) return old;
            return {
              ...old,
              active_patient: old.active_patient?.appointment_id === appointmentId ? null : old.active_patient,
            };
          }
        );
      }

      return { prevAppointments, prevQueue, prevDashboard };
    },
    onError: (_err, _appointmentId, context) => {
      if (context?.prevAppointments) {
        queryClient.setQueryData(clinicQueryKeys.appointments(orgId), context.prevAppointments);
      }
      if (context?.prevQueue) {
        queryClient.setQueryData(clinicQueryKeys.queue(orgId), context.prevQueue);
      }
      if (context?.prevDashboard) {
        queryClient.setQueryData(clinicQueryKeys.dashboard(orgId), context.prevDashboard);
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
    },
  });
}

export function useSkipPatientMutation(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (appointmentId: string) =>
      httpClient.post(`/api/v1/appointments/${appointmentId}/requeue`, {}, { orgId }),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });
      notifyClinicSync();
    },
  });
}

interface ReschedulePayload {
  appointmentId: string;
  new_date: string;
  new_time: string;
  reason?: string;
}

export function useRescheduleAppointmentMutation(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ appointmentId, new_date, new_time }: ReschedulePayload) => {
      const scheduled_at = clinicLocalDateTime(new_date, new_time);
      return httpClient.patch(
        `/api/v1/appointments/${appointmentId}/reschedule`,
        { scheduled_at },
        { orgId },
      );
    },
    onMutate: async ({ appointmentId, new_date, new_time }: ReschedulePayload) => {
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });

      const prevAppointments = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.appointments(orgId));
      const prevQueue = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.queue(orgId));
      const prevDashboard = queryClient.getQueryData<ClinicLiveDashboardData>(clinicQueryKeys.dashboard(orgId));

      const parsedTime = parseTimeToHHmm(new_time);
      const scheduledAtIso = new Date(`${new_date}T${parsedTime}:00`).toISOString();

      const applyMove = (item: AppointmentItem): AppointmentItem =>
        item.id === appointmentId
          ? {
              ...item,
              appointment_date: new_date,
              appointment_time: parsedTime,
              scheduled_at: scheduledAtIso,
            }
          : item;

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.appointments(orgId),
        (old = []) => old.map(applyMove),
      );

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.queue(orgId),
        (old = []) => old.map(applyMove),
      );

      return { prevAppointments, prevQueue, prevDashboard };
    },
    onError: (_err, _vars, context) => {
      if (context?.prevAppointments) {
        queryClient.setQueryData(clinicQueryKeys.appointments(orgId), context.prevAppointments);
      }
      if (context?.prevQueue) {
        queryClient.setQueryData(clinicQueryKeys.queue(orgId), context.prevQueue);
      }
      if (context?.prevDashboard) {
        queryClient.setQueryData(clinicQueryKeys.dashboard(orgId), context.prevDashboard);
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries(
        { queryKey: clinicQueryKeys.appointments(orgId) },
        { cancelRefetch: false },
      );
      queryClient.invalidateQueries(
        { queryKey: clinicQueryKeys.queue(orgId) },
        { cancelRefetch: false },
      );
    },
  });
}

export function useCancelAppointmentMutation(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ appointmentId, reason }: { appointmentId: string; reason?: string }) =>
      httpClient.post(
        `/api/v1/appointments/${appointmentId}/cancel`,
        { reason },
        { orgId },
      ),
    onMutate: async ({ appointmentId }) => {
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.queue(orgId) });
      await queryClient.cancelQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });

      const prevAppointments = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.appointments(orgId));
      const prevQueue = queryClient.getQueryData<AppointmentItem[]>(clinicQueryKeys.queue(orgId));
      const prevDashboard = queryClient.getQueryData<ClinicLiveDashboardData>(clinicQueryKeys.dashboard(orgId));

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.appointments(orgId),
        (old = []) =>
          old.map((item) =>
            item.id === appointmentId ? { ...item, status: 'cancelled' as const } : item
          )
      );

      queryClient.setQueryData<AppointmentItem[]>(
        clinicQueryKeys.queue(orgId),
        (old = []) => old.filter((item) => item.id !== appointmentId)
      );

      if (prevDashboard) {
        queryClient.setQueryData<ClinicLiveDashboardData>(
          clinicQueryKeys.dashboard(orgId),
          (old) => {
            if (!old) return old;
            return {
              ...old,
              active_patient: old.active_patient?.appointment_id === appointmentId ? null : old.active_patient,
              waiting_queue: old.waiting_queue.filter((item) => item.appointment_id !== appointmentId),
            };
          }
        );
      }

      return { prevAppointments, prevQueue, prevDashboard };
    },
    onError: (_err, _vars, context) => {
      if (context?.prevAppointments) {
        queryClient.setQueryData(clinicQueryKeys.appointments(orgId), context.prevAppointments);
      }
      if (context?.prevQueue) {
        queryClient.setQueryData(clinicQueryKeys.queue(orgId), context.prevQueue);
      }
      if (context?.prevDashboard) {
        queryClient.setQueryData(clinicQueryKeys.dashboard(orgId), context.prevDashboard);
      }
    },
    onSettled: () => {
      const opts = { cancelRefetch: false };
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.appointments(orgId) }, opts);
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.queue(orgId) }, opts);
      queryClient.invalidateQueries({ queryKey: clinicQueryKeys.slots(orgId) }, opts);
    },
  });
}

interface BulkResult {
  succeeded: number;
  failed: number;
  results: Array<{ appointment_id: string; ok: boolean; error?: string | null }>;
}

function invalidateAllSchedule(queryClient: ReturnType<typeof useQueryClient>, orgId?: string | null) {
  queryClient.invalidateQueries({ queryKey: clinicQueryKeys.dashboard(orgId) });
  queryClient.invalidateQueries({ queryKey: clinicQueryKeys.queue(orgId) });
  queryClient.invalidateQueries({ queryKey: clinicQueryKeys.appointments(orgId) });
  queryClient.invalidateQueries({ queryKey: clinicQueryKeys.slots(orgId) });
  queryClient.invalidateQueries({ queryKey: ["clinic", "arrival-options", orgId] });
  notifyClinicSync();
}

export function useBulkRescheduleMutation(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload:
      | {
          appointmentIds: string[];
          new_date: string;
          new_time: string;
          preserveTimeOfDay?: boolean;
        }
      | {
          items: Array<{ appointmentId: string; new_date: string; new_time: string }>;
        }
    ) => {
      if ('items' in payload) {
        const items = payload.items.map(({ appointmentId, new_date, new_time }) => {
          const parsed = parseTimeToHHmm(new_time);
          return {
            appointment_id: appointmentId,
            scheduled_at: clinicLocalDateTime(new_date, new_time),
          };
        });
        return httpClient.post<BulkResult>(
          `/api/v1/appointments/bulk/reschedule`,
          { items },
          { orgId },
        );
      }
      const scheduled_at = clinicLocalDateTime(payload.new_date, payload.new_time);
      return httpClient.post<BulkResult>(
        `/api/v1/appointments/bulk/reschedule`,
        {
          appointment_ids: payload.appointmentIds,
          scheduled_at,
          preserve_time_of_day: Boolean(payload.preserveTimeOfDay),
        },
        { orgId },
      );
    },
    onSuccess: () => invalidateAllSchedule(queryClient, orgId),
  });
}

export function useBulkNoShowMutation(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { appointmentIds: string[] }) =>
      httpClient.post<BulkResult>(
        `/api/v1/appointments/bulk/no-show`,
        { appointment_ids: payload.appointmentIds },
        { orgId },
      ),
    onSuccess: () => invalidateAllSchedule(queryClient, orgId),
  });
}

export function useBulkCancelMutation(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { appointmentIds: string[]; reason?: string }) =>
      httpClient.post<BulkResult>(
        `/api/v1/appointments/bulk/cancel`,
        { appointment_ids: payload.appointmentIds, reason: payload.reason },
        { orgId },
      ),
    onSuccess: () => invalidateAllSchedule(queryClient, orgId),
  });
}
