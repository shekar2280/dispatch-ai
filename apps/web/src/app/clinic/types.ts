export interface BillItem {
  id?: string;
  name: string;
  quantity?: number;
  unit_price?: number;
  amount: number;
  category?: 'consultation' | 'medicine' | 'procedure' | 'other' | string;
}

export interface ClinicBillingCatalogItem {
  id: string;
  name: string;
  unit_price: number;
  category: 'medicine' | 'procedure' | 'other' | string;
  unit?: string;
  active?: boolean;
}

export interface ClinicBillingCatalog {
  billing_catalog: ClinicBillingCatalogItem[];
  consultation_fee?: number | null;
  currency_symbol?: string | null;
}

export interface AppointmentItem {
  gender?: string | null;
  blood_group?: string | null;
  address?: string | null;
  dob?: string | null;
  reported_age?: number | null;
  age_unit?: 'years' | 'months' | null;
  bill_finalized_at?: string | null;
  urgency_reason?: string | null;
  doctor_name?: string | null;
  id: string;
  patient_id?: string;
  patient_name: string;
  patient_phone: string;
  scheduled_at?: string;
  appointment_date?: string;
  appointment_time?: string;
  status:
    | "scheduled"
    | "arrived"
    | "in_progress"
    | "completed"
    | "cancelled"
    | "skipped"
    | "no_show";
  chief_complaint?: string;
  source: "ai_voice" | "walk_in" | "manual";
  payment_status: "paid" | "pending";
  payment_method?: string | null;
  fee: number;
  amount_paid?: number;
  balance_due?: number;
  payment_receipts?: Array<{ id: string; amount: number; method: string; reference?: string | null; received_at: string; received_by?: string | null; received_by_name?: string | null }>;
  bill_items?: BillItem[];
  doctor_id?: string | null;
  appointment_window_start?: string | null;
  appointment_window_end?: string | null;
  arrived_at?: string | null;
  called_at?: string | null;
  created_at?: string;
  doctor_notes?: string | null;
  notes?: string | null;
  vitals?: Record<string, any> | null;
  prescriptions?: any[] | null;
  custom_fields?: Record<string, string | number | boolean | null> | null;
}

export interface ClinicSlotItem {
  time: string;
  session: "morning" | "evening";
  start_time: string;
  end_time: string;
  available: boolean;
  status_type: "AVAILABLE" | "PAST" | "BOOKED";
  window_state?: "OPEN" | "CLOSED";
  booking_quota?: number;
  capacity?: number;
  booked_count?: number;
  booked_patients?: Array<{
    appointment_id: string;
    patient_name: string;
    patient_phone: string;
    chief_complaint?: string;
    status: string;
    source: string;
    payment_status?: string;
    appointment_time?: string;
  }>;
}

export interface ClinicDailySlotsResponse {
  org_id: string;
  target_date: string;
  is_open: boolean;
  reason?: string;
  slot_duration_minutes: number;
  slot_buffer_minutes: number;
  max_daily_patients: number;
  total_booked: number;
  is_capacity_reached: boolean;
  slots: ClinicSlotItem[];
  emergency_phone?: string;
  closure?: {
    id: string;
    title: string;
    override_type: string;
    start_date: string;
    end_date: string;
    reason?: string;
    emergency_phone?: string;
  };
}

interface ClinicPreviousVisit {
  appointment_id: string;
  date: string;
  time?: string;
  chief_complaint?: string;
  doctor_notes?: string;
  diagnosis?: string;
  status?: string;
}

export interface ClinicLivePatient {
  appointment_id: string;
  patient_id?: string;
  patient_name: string;
  patient_phone: string;
  appointment_time: string;
  start_time?: string;
  end_time?: string;
  status: AppointmentItem["status"];
  chief_complaint?: string;
  doctor_notes?: string;
  fee: number;
  payment_status: "paid" | "pending";
  source: "ai_voice" | "walk_in" | "manual";
  gender?: string | null;
  blood_group?: string | null;
  age?: string | null;
  dob?: string | null;
  diagnosis?: string | null;
  allergies?: string[];
  chronic_conditions?: string[];
  previous_visits?: ClinicPreviousVisit[];
  bill_items?: BillItem[];
}

interface ClinicEmergencyCallback {
  session_id: string;
  caller_phone: string;
  emergency_reason: string;
  call_time: string;
  duration_seconds: number;
  severity: string;
  audio_url?: string | null;
  transcript_snippet?: string | null;
}

interface ClinicDashboardSummary {
  total_today: number;
  completed_count: number;
  in_room_count: number;
  waiting_count: number;
  no_show_count: number;
  revenue_collected: number;
  revenue_pending: number;
}

export interface ClinicLiveDashboardData {
  doctor_name: string;
  clinic_name: string;
  specialty: string;
  today_date: string;
  today_date_label: string;
  summary: ClinicDashboardSummary;
  active_patient: ClinicLivePatient | null;
  next_patient: ClinicLivePatient | null;
  waiting_queue: ClinicLivePatient[];
  emergency_callbacks: ClinicEmergencyCallback[];
}

interface ClinicAnalyticsDailyTrend {
  date: string;
  day_label: string;
  total: number;
  completed: number;
  no_show: number;
}

export interface ClinicAnalyticsData {
  org_id: string;
  clinic_name: string;
  lead_doctor_name: string;
  period?: "week" | "month" | "year";
  total_appointments?: number;
  completed_count?: number;
  completion_rate_pct?: number;
  no_show_rate_pct: number;
  slot_utilization_pct: number;
  total_patients_registered: number;
  total_revenue?: number;
  upi_revenue?: number;
  cash_revenue?: number;
  source_breakdown: {
    ai_voice: number;
    walk_in: number;
    manual: number;
  };
  daily_trends: ClinicAnalyticsDailyTrend[];
  total_appointments_30d?: number;
  completed_count_30d?: number;
}

export interface ClinicRevenueTransactionItem {
  id: string;
  patient_name: string;
  patient_phone: string;
  fee_amount: number;
  amount_paid?: number;
  balance_due?: number;
  status: "settled" | "pending";
  payment_method: "UPI" | "Cash" | "Card" | "Pending";
  source: string;
  appointment_date: string;
  appointment_time: string;
  collected_at?: string | null;
  collected_date?: string | null;
  collected_time?: string | null;
  bill_items?: BillItem[];
}

export interface ClinicRevenueResponse {
  org_id: string;
  period: "today" | "week" | "month" | "all";
  total_settled: number;
  total_pending: number;
  upi_total: number;
  cash_total: number;
  billed_today?: number;
  collected_today?: number;
  outstanding_today?: number;
  today?: string;
  transactions: ClinicRevenueTransactionItem[];
  currency_code?: string | null;
  currency_symbol?: string | null;
}

export interface ClinicCallSessionItem {
  id: string;
  org_id: string;
  caller_phone: string;
  patient_id?: string | null;
  patient_name?: string | null;
  appointment_id?: string | null;
  started_at: string;
  ended_at?: string | null;
  duration_seconds: number | null;
  transcript: { role: string; text: string; at?: string }[];
  summary: string | null;
  recording_path?: string | null;
}

export interface PatientRecordItem {
  id: string;
  name: string;
  phone: string;
  dob?: string | null;
  gender?: string | null;
  blood_group?: string | null;
  age_gender: string;
  last_visit: string;
  total_visits: number;
  allergies?: string;
  chronic_conditions?: string;
  diagnosis?: string;
  notes?: string[];
  note_entries?: { id: string; text: string; created_at: string; author_name: string; author_id?: string | null }[];
  visit_history?: { id: string; date: string | null; status: string; doctor_notes?: string; diagnosis?: string }[];
}

export interface EmergencyBlock {
  id: string;
  date: string;
  scope: "full_day" | "remainder_of_day";
  blockedFromTime?: string;
  reason: string;
  createdAt: string;
}

export interface DoctorLeave {
  id: string;
  startDate: string;
  endDate: string;
  reason: string;
  createdAt: string;
  collisionAction?: "prepone" | "postpone" | "manual_triage";
}

export interface DateOverride {
  id: string;
  date: string;
  overrideType: "open_special" | "custom_hours" | "closed_special";
  morningStart?: string;
  morningEnd?: string;
  eveningStart?: string;
  eveningEnd?: string;
  reason?: string;
}

export interface RescheduleSuggestion {
  date: string;
  slotTime: string;
  isSpilloverBuffer: boolean;
  availableRemainingCapacity: number;
}

export interface RescheduleAuditItem {
  id: string;
  appointmentId: string;
  patientName: string;
  patientPhone: string;
  originalDate: string;
  originalSlot: string;
  newDate: string;
  newSlot: string;
  triggerReason: "emergency_block" | "doctor_leave" | "manual_doctor_transfer";
  notificationStatus: "sent" | "pending" | "failed";
  createdAt: string;
}

export interface DaySchedule {
  isOpen: boolean;
  morningStart: string;
  morningEnd: string;
  eveningStart: string;
  eveningEnd: string;
  windows?: Array<{ name: string; start: string; end: string }>;
}

export interface ClinicExceptionItem {
  id: string;
  org_id: string;
  starts_on: string;
  ends_on: string;
  is_closed: boolean;
  opens_at?: string | null;
  closes_at?: string | null;
  note?: string | null;
}

export interface VoicePersona {
  id: string;
  label: string;
  desc: string;
  provider: "deepgram";
  sampleAudio?: string;
  tier: "starter" | "pro";
  category: "standard" | "studio";
  gender: "feminine" | "masculine";
  accent: string;
  language: string;
  badge?: string;
  role?: string;
  tone?: string;
  defaultPhrase?: string;
}

export interface LanguageOption {
  id: string;
  name: string;
  nativeName: string;
  flag: string;
  region: "indian" | "global";
  category?: string;
  defaultPhrase: string;
  transliteratedPhrase?: string;
  scriptPhrase?: string;
  voices: string[];
}

export interface LanguageMode {
  id: string;
  label: string;
  desc: string;
}

export interface ClinicProfile {
  clinicName: string;
  doctorName: string;
  doctorEmail: string;
  doctorPhone: string;
  registrationNumber: string;
  city: string;
  clinicAddress: string;
  timezone: string;
  specialty: string;
  consultationFee: string;
  emergencyPhone: string;
  defaultGreetingPrompt: string;
}

export interface GreetingLanguage {
  id: "en" | "hi" | "kn" | "te" | "ta" | "mr" | "bn" | "gu";
  name: string;
  nativeName: string;
  flag: string;
  template: string;
  scriptTemplate?: string;
  friendlyTemplate?: string;
  conciseTemplate?: string;
}

export interface PrescriptionMedication {
  id?: string;
  prescription_id?: string;
  medicine_name: string;
  generic_name?: string | null;
  dosage: string;
  frequency: string;
  duration: string;
  route?: string;
  instructions?: string | null;
  quantity?: number | null;
  refills?: number;
  sort_order?: number;
  created_at?: string;
}

export interface Prescription {
  id: string;
  org_id: string;
  appointment_id: string;
  patient_id: string;
  doctor_id?: string | null;
  diagnosis?: string | null;
  clinical_notes?: string | null;
  follow_up_date?: string | null;
  follow_up_instructions?: string | null;
  is_printed: boolean;
  created_at: string;
  updated_at: string;
  items: PrescriptionMedication[];
}

export interface ClinicalVitals {
  id?: string;
  org_id?: string;
  appointment_id?: string;
  patient_id?: string;
  recorded_by?: string | null;
  bp_systolic?: number | null;
  bp_diastolic?: number | null;
  pulse_bpm?: number | null;
  temperature_f?: number | null;
  weight_kg?: number | null;
  height_cm?: number | null;
  spo2_percent?: number | null;
  respiratory_rate?: number | null;
  blood_sugar_mg_dl?: number | null;
  notes?: string | null;
  recorded_at?: string;
  created_at?: string;
}

interface DoctorRevenueItem {
  doctor_id: string;
  doctor_name: string;
  specialization: string;
  patient_count: number;
  billed_revenue: number;
}

interface PendingBillItem {
  appointment_id: string;
  patient_name: string;
  patient_phone?: string | null;
  appointment_time?: string;
  fee: number;
  payment_status: string;
}

export interface DailyCashReconciliation {
  org_id: string;
  target_date: string;
  cash_total: number;
  cash_count: number;
  upi_total: number;
  upi_count: number;
  total_collected: number;
  total_transactions: number;
  doctor_breakdown: DoctorRevenueItem[];
  pending_bills: PendingBillItem[];
}
