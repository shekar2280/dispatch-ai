import { useSyncExternalStore } from "react";
import {
  EmergencyBlock,
  DoctorLeave,
  DateOverride,
  RescheduleAuditItem,
  PatientRecordItem,
} from "./types";

interface ClinicStoreState {
  followUpVisit: {
    id: string;
    patient_id?: string;
    patient_name: string;
    patient_phone: string;
    doctor_id?: string | null;
  } | null;
  setFollowUpVisit: (visit: ClinicStoreState["followUpVisit"]) => void;
  orgId: string | null;
  doctorId: string | null;
  setTenantSession: (orgId: string, doctorId?: string) => void;

  activeRole: "doctor" | "receptionist";
  setActiveRole: (role: "doctor" | "receptionist") => void;

  isDayBlocked: boolean;
  isBookingModalOpen: boolean;
  bookingModalType: "Walk-in" | "Pre-booked";
  bookingInitialDate: string | null;
  bookingInitialTime: string | null;
  leaves: DoctorLeave[];
  dateOverrides: DateOverride[];
  emergencyBlocks: EmergencyBlock[];
  rescheduleAudits: RescheduleAuditItem[];
  patients: PatientRecordItem[];
  missedCallsCount: number;
  setMissedCallsCount: (count: number) => void;
  lastViewedCallsTimestamp: number | null;
  viewedCallsByOrg: Record<string, number>;
  markCallsAsViewed: () => void;

  activeSettingsTab:
    | "doctor-profile"
    | "ai-voice"
    | "opd-schedule"
    | "staff-access"
    | "billing-catalog"
    | "intake-services";
  setActiveSettingsTab: (
    tab:
      | "doctor-profile"
      | "ai-voice"
      | "opd-schedule"
      | "staff-access"
      | "billing-catalog"
      | "intake-services",
  ) => void;
  setBookingModalOpen: (open: boolean) => void;
  setBookingModalType: (type: "Walk-in" | "Pre-booked") => void;
  setBookingInitialSlot: (date: string | null, time: string | null) => void;
  toggleDayEmergencyBlock: () => void;
  setDayEmergencyBlock: (blocked: boolean) => void;
  triggerEmergencyBlock: (
    scope: "full_day" | "remainder_of_day",
    reason: string,
    blockedFromTime?: string,
  ) => void;
  clearEmergencyBlock: (id: string) => void;
  addLeave: (leave: Omit<DoctorLeave, "id" | "createdAt">) => void;
  removeLeave: (id: string) => void;
  addDateOverride: (override: Omit<DateOverride, "id">) => void;
  removeDateOverride: (id: string) => void;
  transferAppointment: (
    id: string,
    newDate: string,
    newTime: string,
    reason?: string,
  ) => void;
  savePatientNote: (id: string, note: string) => void;
}

const STORAGE_KEY = "clinic-store-storage";

function getStoredState(): Partial<ClinicStoreState> {
  if (typeof window === "undefined") return {};
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed?.state && typeof parsed.state === "object" ? parsed.state : {};
  } catch {
    return {};
  }
}

function persistState(state: ClinicStoreState) {
  if (typeof window === "undefined") return;
  try {
    const dataToSave = {
      followUpVisit: state.followUpVisit,
      orgId: state.orgId,
      doctorId: state.doctorId,
      activeRole: state.activeRole,
      activeSettingsTab: state.activeSettingsTab,
      isDayBlocked: state.isDayBlocked,
      leaves: state.leaves,
      dateOverrides: state.dateOverrides,
      emergencyBlocks: state.emergencyBlocks,
      rescheduleAudits: state.rescheduleAudits,
      patients: state.patients,
      missedCallsCount: state.missedCallsCount,
      lastViewedCallsTimestamp: state.lastViewedCallsTimestamp,
      viewedCallsByOrg: state.viewedCallsByOrg,
    };
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ state: dataToSave }));
  } catch {}
}

const listeners = new Set<() => void>();

const initialValues: Omit<
  ClinicStoreState,
  | "setFollowUpVisit"
  | "setTenantSession"
  | "setActiveRole"
  | "setActiveSettingsTab"
  | "setBookingModalOpen"
  | "setBookingModalType"
  | "setBookingInitialSlot"
  | "toggleDayEmergencyBlock"
  | "setDayEmergencyBlock"
  | "triggerEmergencyBlock"
  | "clearEmergencyBlock"
  | "addLeave"
  | "removeLeave"
  | "addDateOverride"
  | "removeDateOverride"
  | "transferAppointment"
  | "savePatientNote"
  | "setMissedCallsCount"
  | "markCallsAsViewed"
> = {
  followUpVisit: null,
  orgId: null,
  doctorId: null,
  activeRole: "doctor",
  activeSettingsTab: "doctor-profile",
  isDayBlocked: false,
  isBookingModalOpen: false,
  bookingModalType: "Pre-booked",
  bookingInitialDate: null,
  bookingInitialTime: null,
  leaves: [],
  dateOverrides: [],
  emergencyBlocks: [],
  rescheduleAudits: [],
  patients: [],
  missedCallsCount: 0,
  lastViewedCallsTimestamp: null,
  viewedCallsByOrg: {},
};

let storeState: ClinicStoreState = {
  ...initialValues,
  ...getStoredState(),
  setFollowUpVisit: (visit) => {
    storeState = { ...storeState, followUpVisit: visit };
    persistState(storeState);
    notify();
  },
  setTenantSession: (orgId: string, doctorId?: string) => {
    storeState = {
      ...storeState,
      orgId,
      doctorId: doctorId || null,
      missedCallsCount:
        storeState.orgId === orgId ? storeState.missedCallsCount : 0,
      lastViewedCallsTimestamp:
        storeState.viewedCallsByOrg[orgId] ?? null,
    };
    persistState(storeState);
    notify();
  },
  setActiveRole: (role) => {
    storeState = { ...storeState, activeRole: role };
    persistState(storeState);
    notify();
  },
  setActiveSettingsTab: (tab) => {
    storeState = { ...storeState, activeSettingsTab: tab };
    persistState(storeState);
    notify();
  },
  setBookingModalOpen: (open) => {
    storeState = {
      ...storeState,
      isBookingModalOpen: open,
      followUpVisit: open ? storeState.followUpVisit : null,
      bookingInitialDate: open ? storeState.bookingInitialDate : null,
      bookingInitialTime: open ? storeState.bookingInitialTime : null,
    };
    persistState(storeState);
    notify();
  },
  setBookingModalType: (type) => {
    storeState = { ...storeState, bookingModalType: type };
    persistState(storeState);
    notify();
  },
  setBookingInitialSlot: (date, time) => {
    storeState = {
      ...storeState,
      bookingInitialDate: date,
      bookingInitialTime: time,
    };
    persistState(storeState);
    notify();
  },
  toggleDayEmergencyBlock: () => {
    storeState = { ...storeState, isDayBlocked: !storeState.isDayBlocked };
    persistState(storeState);
    notify();
  },
  setDayEmergencyBlock: (blocked) => {
    storeState = { ...storeState, isDayBlocked: blocked };
    persistState(storeState);
    notify();
  },
  triggerEmergencyBlock: (scope, reason, blockedFromTime) => {
    const todayISO = new Date().toISOString().split("T")[0];
    const newBlock: EmergencyBlock = {
      id: `block-${Date.now()}`,
      date: todayISO,
      scope,
      blockedFromTime,
      reason,
      createdAt: new Date().toISOString(),
    };
    storeState = {
      ...storeState,
      isDayBlocked: true,
      emergencyBlocks: [newBlock, ...storeState.emergencyBlocks],
    };
    persistState(storeState);
    notify();
  },
  clearEmergencyBlock: (id) => {
    const filtered = storeState.emergencyBlocks.filter((b) => b.id !== id);
    storeState = {
      ...storeState,
      emergencyBlocks: filtered,
      isDayBlocked: filtered.length > 0,
    };
    persistState(storeState);
    notify();
  },
  addLeave: (leave) => {
    const newLeave: DoctorLeave = {
      ...leave,
      id: `leave-${Date.now()}`,
      createdAt: new Date().toISOString(),
    };
    storeState = {
      ...storeState,
      leaves: [newLeave, ...storeState.leaves],
    };
    persistState(storeState);
    notify();
  },
  removeLeave: (id) => {
    storeState = {
      ...storeState,
      leaves: storeState.leaves.filter((l) => l.id !== id),
    };
    persistState(storeState);
    notify();
  },
  addDateOverride: (override) => {
    const newOverride: DateOverride = {
      ...override,
      id: `ovr-${Date.now()}`,
    };
    storeState = {
      ...storeState,
      dateOverrides: [newOverride, ...storeState.dateOverrides],
    };
    persistState(storeState);
    notify();
  },
  removeDateOverride: (id) => {
    storeState = {
      ...storeState,
      dateOverrides: storeState.dateOverrides.filter((o) => o.id !== id),
    };
    persistState(storeState);
    notify();
  },
  transferAppointment: (id, newDate, newTime, reason = "manual_doctor_transfer") => {
    const audit: RescheduleAuditItem = {
      id: `audit-${Date.now()}-${Math.random().toString(36).substring(2, 6)}`,
      appointmentId: id,
      patientName: "Transferred Patient",
      patientPhone: "",
      originalDate: "Today",
      originalSlot: "",
      newDate,
      newSlot: newTime,
      triggerReason:
        (reason as RescheduleAuditItem["triggerReason"]) ||
        "manual_doctor_transfer",
      notificationStatus: "sent",
      createdAt: new Date().toISOString(),
    };
    storeState = {
      ...storeState,
      rescheduleAudits: [audit, ...storeState.rescheduleAudits],
    };
    persistState(storeState);
    notify();
  },
  savePatientNote: (id, note) => {
    storeState = {
      ...storeState,
      patients: storeState.patients.map((p) =>
        p.id === id ? { ...p, notes: [note, ...(p.notes || [])] } : p,
      ),
    };
    persistState(storeState);
    notify();
  },
  setMissedCallsCount: (count) => {
    storeState = { ...storeState, missedCallsCount: count };
    persistState(storeState);
    notify();
  },
  markCallsAsViewed: () => {
    if (!storeState.orgId) return;
    const timestamp = Date.now();
    storeState = {
      ...storeState,
      missedCallsCount: 0,
      lastViewedCallsTimestamp: timestamp,
      viewedCallsByOrg: {
        ...storeState.viewedCallsByOrg,
        [storeState.orgId]: timestamp,
      },
    };
    persistState(storeState);
    notify();
  },
};

function notify() {
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useClinicStore(): ClinicStoreState;
export function useClinicStore<U>(selector: (state: ClinicStoreState) => U): U;
export function useClinicStore<U>(
  selector?: (state: ClinicStoreState) => U,
): U | ClinicStoreState {
  return useSyncExternalStore(
    subscribe,
    () => (selector ? selector(storeState) : storeState),
    () => (selector ? selector(storeState) : storeState),
  );
}

useClinicStore.getState = () => storeState;
useClinicStore.setState = (
  updater:
    | Partial<ClinicStoreState>
    | ((prev: ClinicStoreState) => Partial<ClinicStoreState>),
) => {
  const next = typeof updater === "function" ? updater(storeState) : updater;
  storeState = { ...storeState, ...next };
  persistState(storeState);
  notify();
};
useClinicStore.subscribe = subscribe;
useClinicStore.getInitialState = () => ({
  ...initialValues,
  ...storeState,
});
