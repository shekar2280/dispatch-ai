import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { httpClient } from "@/lib/api/httpClient";
import { createClient } from "@/lib/supabase/client";
import { API_ROUTES } from "@/lib/constants";
import {
  ClinicLiveDashboardData,
  ClinicDailySlotsResponse,
  ClinicAnalyticsData,
  ClinicRevenueResponse,
  AppointmentItem,
  PatientRecordItem,
  ClinicCallSessionItem,
  ClinicBillingCatalog,
} from "../types";
import { DEFAULT_INTAKE_SCHEMA, type IntakeSchema } from "./useClinicQuery";

export const clinicQueryKeys = {
  all: ["clinic"] as const,
  dashboard: (orgId?: string | null) =>
    [...clinicQueryKeys.all, "dashboard", orgId] as const,
  slots: (orgId?: string | null, date?: string | null) =>
    date
      ? ([...clinicQueryKeys.all, "slots", orgId, date] as const)
      : ([...clinicQueryKeys.all, "slots", orgId] as const),
  appointments: (orgId?: string | null, date?: string | null) =>
    date
      ? ([...clinicQueryKeys.all, "appointments", orgId, date] as const)
      : ([...clinicQueryKeys.all, "appointments", orgId] as const),
  queue: (orgId?: string | null) =>
    [...clinicQueryKeys.all, "queue", orgId] as const,
  analytics: (orgId?: string | null, period?: string) =>
    period
      ? ([...clinicQueryKeys.all, "analytics", orgId, period] as const)
      : ([...clinicQueryKeys.all, "analytics", orgId] as const),
  revenue: (orgId?: string | null, period?: string) =>
    period
      ? ([...clinicQueryKeys.all, "revenue", orgId, period] as const)
      : ([...clinicQueryKeys.all, "revenue", orgId] as const),
  patients: (orgId?: string | null) =>
    [...clinicQueryKeys.all, "patients", orgId] as const,
  calls: (orgId?: string | null) =>
    [...clinicQueryKeys.all, "calls", orgId] as const,
  billingCatalog: (orgId?: string | null) =>
    [...clinicQueryKeys.all, "billing-catalog", orgId] as const,
};

export function useClinicBillingCatalogQuery(orgId?: string | null) {
  const queryClient = useQueryClient();
  return useQuery({
    queryKey: clinicQueryKeys.billingCatalog(orgId),
    queryFn: async ({ signal }) => {
      const raw = await queryClient.ensureQueryData({
        queryKey: ["clinic-organization", orgId],
        queryFn: ({ signal: fetchSignal }) =>
          httpClient.get<any>(`/api/v1/org/${orgId}`, { orgId, signal: fetchSignal }),
        staleTime: 300_000,
      });
      const org = raw;
      return {
        billing_catalog: Array.isArray(org.billing_catalog)
          ? org.billing_catalog.filter((x: any) => x.active !== false)
          : [],
        consultation_fee:
          org.consultation_fee == null ? null : Number(org.consultation_fee),
        currency_symbol: raw.currency_symbol || null,
      } as ClinicBillingCatalog;
    },
    enabled: Boolean(orgId),
    staleTime: 60_000,
  });
}

export function useClinicDashboardQuery(orgId?: string | null) {
  return useQuery({
    queryKey: clinicQueryKeys.dashboard(orgId),
    queryFn: ({ signal }) =>
      httpClient.get<ClinicLiveDashboardData>(
        "/api/v1/appointments/dashboard/live",
        { orgId, signal },
      ),
    enabled: Boolean(orgId),
    staleTime: 1000 * 30,
  });
}

export function useClinicSlotsQuery(
  orgId?: string | null,
  dateStr?: string | null,
  doctorId?: string | null,
  enabled = true,
) {
  return useQuery({
    queryKey: [...clinicQueryKeys.slots(orgId, dateStr || ""), doctorId ?? null],
    queryFn: ({ signal }) =>
      httpClient.get<ClinicDailySlotsResponse>("/api/v1/appointments/slots", {
        orgId,
        signal,
        params: {
          target_date: dateStr,
          ...(doctorId ? { doctor_id: doctorId } : {}),
        },
      }),
    enabled: Boolean(orgId) && Boolean(dateStr) && enabled,
    staleTime: 15_000,
    refetchOnMount: true,
    refetchOnWindowFocus: true,
    refetchInterval: dateStr === new Date().toISOString().slice(0, 10) ? 30_000 : false,
  });
}

export function useClinicAppointmentsQuery(
  orgId?: string | null,
  dateStr?: string | null,
  enabled = true,
) {
  return useQuery({
    queryKey: clinicQueryKeys.appointments(orgId, dateStr),
    queryFn: async ({ signal }) => {
      const raw = await httpClient.get<any[]>("/api/v1/appointments", {
        orgId,
        signal,
        params: {
          org_id: orgId,
          ...(dateStr ? { target_date: dateStr } : {}),
        },
      });
      if (!Array.isArray(raw)) {
        return [];
      }
      return raw.map((appt: any): AppointmentItem => {
        if (
          appt.fee == null ||
          !appt.appointment_date ||
          !appt.appointment_time
        ) {
          throw new Error(
            "Appointment data is incomplete; refresh or contact clinic support.",
          );
        }
        const apptDate = appt.appointment_date || "";
        const apptTime = appt.appointment_time || "";
        return {
          id: appt.id,
          patient_name: appt.patient_name || "Anonymous Patient",
          patient_phone: appt.patient_phone || "",
          patient_id: appt.patient_id,
          dob: appt.dob,
          gender: appt.gender,
          blood_group: appt.blood_group,
          address: appt.address,
          reported_age: appt.reported_age,
          age_unit: appt.age_unit,
          bill_finalized_at: appt.bill_finalized_at,
          urgency_reason: appt.urgency_reason,
          doctor_name: appt.doctor_name,
          appointment_date: apptDate,
          appointment_time: apptTime,
          status: (appt.status as AppointmentItem["status"]) || "scheduled",
          chief_complaint: appt.chief_complaint || "",
          source: (appt.source ||
            (appt.booked_by_type === "VOICE_AI"
              ? "ai_voice"
              : "manual")) as AppointmentItem["source"],
          payment_status: (appt.payment_status ||
            "pending") as AppointmentItem["payment_status"],
          payment_method: appt.payment_method ?? null,
          fee: Number(appt.fee),
          amount_paid: Number(appt.amount_paid || 0),
          balance_due: Number(appt.balance_due ?? appt.fee ?? 0),
          payment_receipts: appt.payment_receipts || [],
          bill_items: appt.bill_items || [],
          doctor_id: appt.doctor_id ?? null,
          appointment_window_start: appt.start_time ?? null,
          appointment_window_end: appt.end_time ?? null,
          arrived_at: appt.arrived_at ?? null,
        };
      });
    },
    enabled: Boolean(orgId && dateStr) && enabled,
    staleTime: 1000 * 60,
    refetchOnWindowFocus: false,
  });
}

export function useClinicAnalyticsQuery(
  orgId?: string | null,
  period: "week" | "month" | "year" = "month",
) {
  return useQuery({
    queryKey: clinicQueryKeys.analytics(orgId, period),
    queryFn: ({ signal }) =>
      httpClient.get<ClinicAnalyticsData>(
        "/api/v1/appointments/analytics/data",
        {
          orgId,
          signal,
          params: { period },
        },
      ),
    enabled: Boolean(orgId),
    staleTime: 1000 * 60,
  });
}

export function useClinicRevenueQuery(
  orgId?: string | null,
  period: "today" | "week" | "month" | "all" = "today",
) {
  return useQuery({
    queryKey: clinicQueryKeys.revenue(orgId, period),
    queryFn: ({ signal }) =>
      httpClient.get<ClinicRevenueResponse>(
        "/api/v1/appointments/revenue/data",
        {
          orgId,
          signal,
          params: { period },
        },
      ),
    enabled: Boolean(orgId),
    staleTime: 1000 * 60,
  });
}

export function useClinicPatientsQuery(
  orgId?: string | null,
  enabled = true,
  options: { page?: number; search?: string; patientId?: string | null } = {},
) {
  return useQuery({
    queryKey: [...clinicQueryKeys.patients(orgId), options],
    queryFn: ({ signal }) =>
      httpClient.get<PatientRecordItem[]>("/api/v1/appointments/patients", {
        orgId,
        signal,
        params: {
          limit: 50,
          offset: ((options.page || 1) - 1) * 50,
          search: options.search || "",
          patient_id: options.patientId,
        },
      }),
    enabled: Boolean(orgId) && enabled,
    staleTime: 60_000,
  });
}

export function useClinicQueueQuery(orgId?: string | null) {
  return useQuery({
    queryKey: clinicQueryKeys.queue(orgId),
    queryFn: ({ signal }) =>
      httpClient.get<AppointmentItem[]>("/api/v1/appointments/queue", {
        orgId,
        signal,
      }),
    enabled: Boolean(orgId),
    staleTime: 1000 * 30,
    refetchOnWindowFocus: false,
  });
}

export function useClinicCallsQuery(
  orgId: string | null,
  options: {
    page: number;
    search: string;
    targetDate: string | null;
    category: string;
  },
) {
  return useQuery({
    queryKey: [...clinicQueryKeys.calls(orgId), options],
    queryFn: ({ signal }) =>
      httpClient.get<{
        logs: ClinicCallSessionItem[];
        counts: { all: number; missed: number; ai: number; emergency: number };
        total: number;
        has_more: boolean;
      }>("/api/v1/calls/daily-call-logs", {
        orgId,
        signal,
        params: {
          limit: 50,
          offset: (options.page - 1) * 50,
          search: options.search,
          target_date: options.targetDate,
          category: options.category,
        },
      }),
    enabled: Boolean(orgId),
    staleTime: 30_000,
  });
}

const SCHEDULE_KEYS = ["appointments", "queue", "dashboard", "slots", "patients"] as const;

export interface VoiceTransferRequest {
  call_id: string;
  room_name?: string | null;
  caller_phone?: string | null;
  caller_name?: string | null;
  language?: string | null;
  reason?: string | null;
  summary: string[];
  requested_at: number;
  expires_in: number;
}

export function useVoiceTransfersQuery(orgId?: string | null) {
  return useQuery({
    queryKey: [...clinicQueryKeys.all, "voice-transfers", orgId] as const,
    queryFn: ({ signal }) =>
      httpClient
        .get<{ transfers: VoiceTransferRequest[] }>("/api/v1/calls/transfers/pending", { orgId, signal })
        .then((res) => res.transfers ?? []),
    enabled: Boolean(orgId),
    refetchInterval: 15_000,
    staleTime: 0,
  });
}

export function keysForEvent(event: string): readonly string[] {
  if (event.startsWith("CALL_TRANSFER_")) return ["voice-transfers", "calls"];
  if (event === "CALL_CONNECTING" || event === "CALL_ANSWERED") return ["calls", "dashboard", "voice-allowance"];
  if (event === "CALL_ENDED") return [...SCHEDULE_KEYS, "calls", "voice-allowance"];
  if (event.startsWith("APPOINTMENT_")) return [...SCHEDULE_KEYS, "called-in"];
  return ["calls", "dashboard"];
}

export function useClinicRealTimeSync(orgId?: string | null) {
  const queryClient = useQueryClient();
  useEffect(() => {
    if (!orgId) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const pending = new Set<string>();
    const scheduleRefresh = (keys: readonly string[] = SCHEDULE_KEYS) => {
      for (const key of keys) pending.add(key);
      if (timer) return;
      timer = setTimeout(() => {
        timer = undefined;
        const keysToRefresh = Array.from(pending);
        pending.clear();
        for (const key of keysToRefresh) {
          void queryClient.invalidateQueries(
            { queryKey: ["clinic", key, orgId], refetchType: "active" },
            { cancelRefetch: false },
          );
        }
      }, 250);
    };
    const broadcast =
      typeof BroadcastChannel !== "undefined"
        ? new BroadcastChannel("dispatch_clinic_sync")
        : null;
    if (broadcast)
      broadcast.onmessage = (event) => {
        if (event.data?.type === "SYNC" && event.data.orgId === orgId)
          scheduleRefresh();
      };
    const supabase = createClient();
    const channel = supabase
      .channel(`clinic-appointments-${orgId}`)
      .on(
        "postgres_changes",
        {
          event: "*",
          schema: "public",
          table: "appointments",
          filter: `org_id=eq.${orgId}`,
        },
        () => scheduleRefresh(),
      )
      .subscribe();

    let closed = false;
    let socket: WebSocket | undefined;
    let wsRetry: ReturnType<typeof setTimeout> | undefined;
    let wsHeartbeat: ReturnType<typeof setInterval> | undefined;
    let attempt = 0;
    const connectWs = async () => {
      if (closed) return;
      const { data } = await supabase.auth.getSession();
      if (closed || !data.session?.access_token) return;
      socket = new WebSocket(API_ROUTES.ws.clinic(orgId));
      socket.onopen = () => {
        socket?.send(JSON.stringify({ type: "auth", token: data.session.access_token }));
        attempt = 0;
        wsHeartbeat = setInterval(() => {
          if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "heartbeat" }));
        }, 20000);
      };
      socket.onmessage = (message) => {
        try {
          const payload = JSON.parse(message.data);
          if (typeof payload?.event === "string") scheduleRefresh(keysForEvent(payload.event));
        } catch { return; }
      };
      socket.onclose = (event) => {
        if (wsHeartbeat) clearInterval(wsHeartbeat);
        if (closed || event.code === 1008) return;
        wsRetry = setTimeout(() => { void connectWs(); }, Math.min(30000, 1000 * 2 ** attempt++));
      };
    };
    void connectWs();

    return () => {
      closed = true;
      if (timer) clearTimeout(timer);
      if (wsRetry) clearTimeout(wsRetry);
      if (wsHeartbeat) clearInterval(wsHeartbeat);
      broadcast?.close();
      if (socket) socket.onclose = null;
      socket?.close();
      void supabase.removeChannel(channel);
    };
  }, [orgId, queryClient]);
}

export function usePatientLookup(
  orgId: string | null,
  phone: string,
  name: string,
  enabled: boolean,
) {
  const [input, setInput] = useState({ phone, name });
  useEffect(() => {
    const timer = setTimeout(() => setInput({ phone, name }), 350);
    return () => clearTimeout(timer);
  }, [phone, name]);
  const settled = input.phone === phone && input.name === name;
  const query = useQuery({
    queryKey: ["clinic", "patient-lookup", orgId, input.phone, input.name],
    queryFn: ({ signal }) =>
      httpClient.get<
        Array<{
          id: string;
          name: string;
          phone: string;
          priority_reason: string | null;
          dob?: string;
          gender?: string;
          blood_group?: string;
          address?: string;
          reported_age?: number;
          age_unit?: "years" | "months";
        }>
      >("/api/v1/appointments/patient-lookup", {
        orgId,
        signal,
        params: input,
      }),
    enabled:
      Boolean(orgId) &&
      enabled &&
      settled &&
      phone.replace(/\D/g, "").length >= 5 &&
      name.trim().length > 0,
    staleTime: 30_000,
  });
  return { ...query, data: settled && enabled ? query.data : undefined };
}

export function useLeaveCollisionQuery(
  orgId: string | null,
  startDate: string,
  endDate: string,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["clinic", "leave-collisions", orgId, startDate, endDate],
    queryFn: ({ signal }) =>
      httpClient.get<{ count: number }>(
        "/api/v1/appointments/leave-collisions",
        { orgId, signal, params: { start_date: startDate, end_date: endDate } },
      ),
    enabled:
      Boolean(orgId) &&
      enabled &&
      Boolean(startDate && endDate) &&
      endDate >= startDate,
    staleTime: 15_000,
  });
}

export function useClinicDoctors(orgId?: string | null, enabled = true) {
  return useQuery({
    queryKey: ["clinic", "doctors", orgId],
    queryFn: () =>
      httpClient.get<Array<{ id: string; name: string }>>(
        "/api/v1/appointments/doctors",
        { orgId },
      ),
    enabled: Boolean(orgId) && enabled,
  });
}

export function useClinicBillingVisits(orgId?: string | null) {
  return useQuery({
    queryKey: ["clinic", "billing", orgId],
    queryFn: () =>
      httpClient.get<AppointmentItem[]>("/api/v1/appointments/billing", {
        orgId,
      }),
    enabled: Boolean(orgId),
  });
}

export function useClinicTimezone(orgId?: string | null) {
  const query = useQuery({
    queryKey: ["clinic-organization", orgId],
    queryFn: () =>
      httpClient.get<{ timezone?: string }>(`/api/v1/org/${orgId}`, { orgId }),
    enabled: Boolean(orgId),
    staleTime: 300000,
  });
  return query.data?.timezone || "";
}

export interface ClinicServiceOption {
  id: string;
  label: string;
  aliases: string[];
}

const EMPTY_SERVICES: ClinicServiceOption[] = [];

export function useClinicServices(orgId?: string | null): ClinicServiceOption[] {
  const query = useQuery({
    queryKey: ["clinic-organization", orgId],
    queryFn: () =>
      httpClient.get<{ services_offered?: Array<{ id: string; label: string; aliases?: string[]; active?: boolean }> }>(
        `/api/v1/org/${orgId}`,
        { orgId },
      ),
    enabled: Boolean(orgId),
    staleTime: 300000,
  });
  const raw = query.data?.services_offered;
  return useMemo(() => {
    if (!Array.isArray(raw) || raw.length === 0) return EMPTY_SERVICES;
    return raw
      .filter((s) => s && s.id && s.label && s.active !== false)
      .map((s) => ({
        id: String(s.id),
        label: String(s.label),
        aliases: Array.isArray(s.aliases) ? s.aliases.map(String) : [],
      }));
  }, [raw]);
}

export function useClinicIntakeSchema(orgId?: string | null): IntakeSchema {
  const query = useQuery({
    queryKey: ["clinic-organization", orgId],
    queryFn: () =>
      httpClient.get<{ intake_schema?: Partial<IntakeSchema> }>(
        `/api/v1/org/${orgId}`,
        { orgId },
      ),
    enabled: Boolean(orgId),
    staleTime: 300000,
  });
  const raw = query.data?.intake_schema;
  return useMemo(() => {
    if (!raw || typeof raw !== "object") return DEFAULT_INTAKE_SCHEMA;
    return {
      core: {
        ...DEFAULT_INTAKE_SCHEMA.core,
        ...(raw.core && typeof raw.core === "object" ? raw.core : {}),
      },
      custom: Array.isArray(raw.custom) ? raw.custom : [],
    };
  }, [raw]);
}

export function useArrivalOptions(
  orgId: string | null,
  date: string,
  doctorId: string,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["clinic", "arrival-options", orgId, date, doctorId],
    queryFn: () =>
      httpClient.get<{ available_slots: string[]; reason?: string; arrival_slots?: Array<{ time: string; expected_arrivals: number; demand: "AVAILABLE" | "BUSY" }>; recommended_slots?: string[]; busy_slots?: string[] }>(
        "/api/v1/appointments/arrival-options",
        { orgId, params: { target_date: date, doctor_id: doctorId } },
      ),
    enabled: Boolean(orgId && date && doctorId && enabled),
  });
}

export interface VoiceAllowanceData {
  status: string;
  limit_seconds: number;
  used_seconds: number;
  reserved_seconds: number;
  remaining_seconds: number;
  max_call_seconds: number;
}

export const voiceAllowanceQueryKey = (orgId?: string | null) => ["clinic", "voice-allowance", orgId] as const;

export function useVoiceAllowanceQuery(orgId?: string | null) {
  return useQuery({
    queryKey: voiceAllowanceQueryKey(orgId),
    queryFn: () =>
      httpClient.get<VoiceAllowanceData>("/api/v1/calls/allowance", {
        orgId,
      }),
    enabled: Boolean(orgId),
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: true,
  });
}

