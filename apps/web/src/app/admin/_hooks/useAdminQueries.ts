'use client';

import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { httpClient } from '@/lib/api/httpClient';

export type RangeKey = '24h' | '7d' | '30d';
export type Severity = 'critical' | 'warning' | 'info';
export type OverallStatus = 'ok' | 'degraded' | 'down';
export type ClinicState = 'active' | 'quiet' | 'setting_up' | 'dormant' | 'deleting';
export type Bucket = 'hour' | 'day';

export interface UsageCostRow {
  id: string;
  call_id: string | null;
  org_id: string | null;
  occurred_at: string;
  provider: string;
  component: string;
  sku: string;
  unit: string;
  quantity: number;
  unit_price_usd: number | null;
  amount: number | null;
  currency: string | null;
  amount_usd: number | null;
  source: 'provider_reported' | 'metered' | 'unpriced' | string;
  status: 'pending' | 'final' | 'unavailable' | string;
  provider_ref: string;
  attempts: number;
  fx_missing: boolean;
}

export interface CallRow {
  id: string;
  org_id: string;
  org_name: string;
  caller_phone: string;
  channel: 'phone' | 'web';
  started_at: string;
  ended_at: string | null;
  live: boolean;
  duration_seconds: number;
  billed_seconds: number | null;
  outcome: string | null;
  end_reason: string | null;
  worst_turn_ms: number | null;
  flags: string[];
  has_recording: boolean;
}

export interface CallPage {
  items: CallRow[];
  total: number;
  limit: number;
  offset: number;
}

export interface LatencyTurn {
  speech_id: string;
  stt_latency_ms: number | null;
  eou_delay_ms: number | null;
  llm_latency_ms: number | null;
  tts_latency_ms: number | null;
  total_latency_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
}

export interface LlmRequest {
  request_id: string | null;
  provider: string | null;
  model: string | null;
  workflow_stage: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number | null;
  status: string | null;
  is_retry: boolean;
  tool_names: string[];
}

export interface CallDetail extends CallRow {
  reserved_seconds: number | null;
  summary: string | null;
  appointment_id: string | null;
  transferred_at: string | null;
  transcript: { role: string; text: string; at: string | null }[];
  recording_url: string | null;
  audio_purged: boolean;
  latency_turns: LatencyTurn[];
  llm_requests: LlmRequest[];
  provider_errors: { category: string | null; recoverable: boolean; status_code: number | null; sanitized_message: string | null }[];
  quality_events: Record<string, unknown>[];
  disconnect_reason: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  cost_lines: UsageCostRow[];
  cost_status: 'pending' | 'partial' | 'final' | 'not_applicable' | string;
  total_cost_usd: number;
  language: string | null;
  twilio_call_sid: string | null;
  twilio_child_sid: string | null;
  has_telemetry: boolean;
  latency_targets_ms: Record<string, number>;
}

export interface PulseMetric {
  key: string;
  value: number;
  previous: number;
  unit: 'count' | 'minutes' | 'percent';
}

export interface SwitchboardTick {
  id: string;
  org_name: string;
  started_at: string;
  duration_seconds: number;
  outcome: string | null;
  live: boolean;
  flagged: boolean;
}

export interface OutcomeBucket {
  at: string;
  booking: number;
  inquiry: number;
  transferred: number;
  emergency: number;
  cancel: number;
  failed: number;
  no_outcome: number;
}

export interface AttentionItem {
  kind: string;
  severity: Severity;
  title: string;
  detail: string;
  href: string;
  at: string | null;
}

export interface Capacity {
  live_calls: number;
  max_concurrent_global: number;
  seconds_today: number;
  daily_seconds_cap: number;
  voice_enabled: boolean;
}

export interface CommandCenter {
  range: RangeKey;
  window_start: string;
  window_end: string;
  bucket: Bucket;
  status: OverallStatus;
  status_reasons: string[];
  capacity: Capacity;
  pulse: PulseMetric[];
  switchboard: SwitchboardTick[];
  switchboard_truncated: boolean;
  outcomes: OutcomeBucket[];
  attention: AttentionItem[];
}

export interface SetupCheck {
  key: string;
  ok: boolean;
  blocking: boolean;
  detail: string;
}

export interface ClinicRow {
  id: string;
  name: string;
  city: string | null;
  country_code: string | null;
  plan: string;
  status: string;
  state: ClinicState;
  voice_minutes: number;
  voice_seconds_used: number;
  calls_in_window: number;
  last_call_at: string | null;
  last_sign_in_at: string | null;
  created_at: string | null;
  failing_checks: number;
}

export interface ClinicPage {
  items: ClinicRow[];
  total: number;
  state_counts: Record<string, number>;
  plan_counts: Record<string, number>;
}

export interface Funnel {
  range: RangeKey;
  steps: { key: string; count: number; stuck: { id: string; name: string }[] }[];
}

export interface FeedbackItem {
  id: string;
  org_id: string | null;
  org_name: string | null;
  user_email: string | null;
  user_name: string | null;
  category: string;
  rating: number | null;
  subject: string | null;
  message: string;
  page: string | null;
  status: 'new' | 'open' | 'waiting_on_clinic' | 'resolved';
  priority: 'low' | 'normal' | 'high' | 'urgent';
  assignee_id: string | null;
  assignee_name: string | null;
  assignee_email: string | null;
  call_id: string | null;
  context: Record<string, unknown>;
  last_activity_at: string | null;
  awaiting: 'admin' | 'clinic' | 'none';
  clinic_unread: boolean;
  resolved_at: string | null;
  created_at: string;
}

export interface FeedbackMessageItem {
  id: string;
  feedback_id: string;
  author_user_id: string | null;
  author_name: string | null;
  author_kind: 'admin' | 'clinic' | 'system';
  body: string;
  internal: boolean;
  created_at: string;
}

export interface FeedbackDetail {
  item: FeedbackItem;
  messages: FeedbackMessageItem[];
  clinic: { id: string; name: string; plan: string; status: string } | null;
  call: CallRow | null;
}

export interface AdminActionItem {
  id: string;
  actor_email: string;
  action: string;
  target_type: string;
  target_id: string | null;
  org_id: string | null;
  org_name: string | null;
  reason: string;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  created_at: string;
}

export interface ClinicDetail {
  id: string;
  name: string;
  phone: string | null;
  city: string | null;
  country_code: string | null;
  timezone: string;
  currency_code: string;
  inbound_voice_number: string | null;
  specialty: string | null;
  created_at: string | null;
  deleted_at: string | null;
  purge_after: string | null;
  plan: string;
  status: string;
  state: ClinicState;
  checks: SetupCheck[];
  usage: {
    voice_minutes: number;
    voice_seconds_used: number;
    calls_in_window: number;
    outcomes: Record<string, number>;
    booking_rate: number;
    cost_usd: number;
    series: OutcomeBucket[];
  };
  team: {
    id: string;
    email: string;
    full_name: string;
    role: string | null;
    is_active: boolean;
    is_platform_admin: boolean;
    last_sign_in_at: string | null;
  }[];
  invitations: { id: string; email: string; role: string; expires_at: string; expired: boolean }[];
  recent_calls: CallRow[];
  feedback: FeedbackItem[];
  actions: AdminActionItem[];
}

export type ClinicAction =
  | { action: 'grant_minutes'; minutes: number; reason: string }
  | { action: 'set_plan'; plan: 'free' | 'starter' | 'pro'; reason: string }
  | { action: 'set_status'; status: 'trialing' | 'active' | 'past_due' | 'cancelled'; reason: string }
  | { action: 'set_user_active'; user_id: string; active: boolean; reason: string }
  | { action: 'revoke_invitation'; invitation_id: string; reason: string }
  | { action: 'cancel_deletion'; reason: string };

export interface Percentiles {
  samples: number;
  p50: number | null;
  p95: number | null;
  p99: number | null;
  target_ms: number | null;
  within_target_pct: number | null;
}

export interface VoiceQuality {
  range: RangeKey;
  bucket: Bucket;
  calls: number;
  calls_with_telemetry: number;
  stages: Record<string, Percentiles>;
  total_series: { at: string; p50: number | null; p95: number | null; samples: number }[];
  outcomes: Record<string, number>;
  rates: Record<string, number>;
  end_reasons: { reason: string; count: number; kind: string }[];
  languages: Record<string, number>;
  quality_events: Record<string, number>;
  models: {
    provider: string;
    model: string;
    requests: number;
    p50_ms: number | null;
    p95_ms: number | null;
    prompt_tokens: number;
    cached_tokens: number;
    completion_tokens: number;
    thinking_tokens: number;
    actual_usd: number;
    retries: number;
    cancelled: number;
  }[];
  worst_calls: CallRow[];
  prompt_tokens: number;
  completion_tokens: number;
}

export interface Headroom {
  key: string;
  label: string;
  used: number;
  limit: number;
  window: 'minute' | 'day';
}

export interface CostSeriesPoint {
  at: string;
  telephony: number;
  sip: number;
  stt: number;
  tts: number;
  llm: number;
  agent: number;
}

export interface ProviderCostRow {
  provider: string;
  component: string;
  sku: string;
  quantity: number;
  unit: string;
  actual_usd: number;
  source_mix: Record<string, number>;
}

export interface Costs {
  range: RangeKey;
  bucket: Bucket;
  actual_usd: number;
  list_value_usd: number;
  previous_actual_usd: number;
  by_source: {
    provider_reported: number;
    metered: number;
    unpriced_quantity_rows: number;
  };
  by_provider: ProviderCostRow[];
  series: CostSeriesPoint[];
  unit_economics: {
    per_call: number | null;
    per_billed_minute: number | null;
    per_voice_booking: number | null;
    per_active_clinic: number | null;
  };
  coverage: {
    calls: number;
    final: number;
    partial: number;
    pending: number;
    not_applicable: number;
  };
  pending_oldest_minutes: number | null;
  top_clinics: { org_id: string; org_name: string; plan: string; calls: number; actual_usd: number }[];
  non_call_usd: number;
  headroom: Headroom[];
}

export interface ProviderPriceRow {
  id: string;
  provider: string;
  sku: string;
  unit: string;
  unit_price_usd: number;
  included_per_month: number;
  tier: 'free' | 'paid';
  effective_from: string;
  effective_to: string | null;
  source_url: string | null;
  note: string | null;
  created_at: string;
}

export interface UnpricedSku {
  provider: string;
  sku: string;
  unit: string;
  rows: number;
}

export interface PriceBookResponse {
  prices: ProviderPriceRow[];
  unpriced_skus: UnpricedSku[];
}

export interface StatementComparisonRow {
  provider: string;
  period_month: string;
  ledger_usd: number;
  api_usd: number | null;
  manual_usd: number | null;
  statement_usd: number | null;
  statement_source: string | null;
  variance_usd: number | null;
  variance_pct: number | null;
}

export interface JobRun {
  name: string;
  interval_seconds: number;
  last_run_at: string | null;
  ok: boolean | null;
  duration_ms: number | null;
  processed: number | null;
  error: string | null;
  overdue: boolean;
}

export interface SystemHealth {
  status: OverallStatus;
  reasons: string[];
  checked_at: string;
  dependencies: { key: string; ok: boolean; detail: string; latency_ms?: number | null; error_type?: string | null }[];
  circuits: { key: string; state: string; failure_count: number; retry_after: number | null }[];
  capacity: Capacity;
  max_concurrent_per_org: number;
  admission_rejections: Record<string, number>;
  database_pool: Record<string, number | boolean>;
  jobs: JobRun[];
}

export interface FeedbackPage {
  items: FeedbackItem[];
  total: number;
  counts: Record<string, number>;
}

export interface AuditPage {
  items: AdminActionItem[];
  total: number;
}

export interface DataOverview {
  admins: { id: string; email: string; full_name: string; last_sign_in_at: string | null }[];
  deletion_queue: { org_id: string; org_name: string; deleted_at: string | null; purge_after: string }[];
  recordings_purged_in_window: number;
  transcripts_retention_days: number;
  audio_retention_days: number;
  retention_job: JobRun | null;
}

export interface SearchHit {
  kind: 'clinic' | 'user' | 'call';
  id: string;
  title: string;
  subtitle: string;
  href: string;
}

type Params = Record<string, string | number | boolean | undefined | null>;

const base = '/api/v1/admin';

export const adminKeys = {
  all: ['admin'] as const,
  command: (range: RangeKey) => ['admin', 'command', range] as const,
  health: ['admin', 'health'] as const,
  calls: (params: Params) => ['admin', 'calls', params] as const,
  call: (id: string | null) => ['admin', 'call', id] as const,
  clinics: (params: Params) => ['admin', 'clinics', params] as const,
  funnel: (range: RangeKey) => ['admin', 'funnel', range] as const,
  clinic: (id: string, range: RangeKey) => ['admin', 'clinic', id, range] as const,
  quality: (range: RangeKey) => ['admin', 'quality', range] as const,
  costs: (range: RangeKey) => ['admin', 'costs', range] as const,
  prices: ['admin', 'costs', 'prices'] as const,
  statements: (months: number) => ['admin', 'costs', 'statements', months] as const,
  inbox: (params: Params) => ['admin', 'inbox', params] as const,
  inboxDetail: (id: string | null) => ['admin', 'inbox', 'detail', id] as const,
  unread: ['admin', 'inbox-unread'] as const,
  audit: (params: Params) => ['admin', 'audit', params] as const,
  data: (range: RangeKey) => ['admin', 'data', range] as const,
  search: (q: string) => ['admin', 'search', q] as const,
};

export function useCommandCenter(range: RangeKey) {
  return useQuery({
    queryKey: adminKeys.command(range),
    queryFn: () => httpClient.get<CommandCenter>(`${base}/command-center`, { params: { range } }),
    refetchInterval: 20_000,
    placeholderData: keepPreviousData,
  });
}

export function useSystemHealth(refetchMs = 30_000) {
  return useQuery({
    queryKey: adminKeys.health,
    queryFn: () => httpClient.get<SystemHealth>(`${base}/health`),
    refetchInterval: refetchMs,
  });
}

export function useAdminCalls(params: Params) {
  return useQuery({
    queryKey: adminKeys.calls(params),
    queryFn: () => httpClient.get<CallPage>(`${base}/calls`, { params }),
    refetchInterval: 20_000,
    placeholderData: keepPreviousData,
  });
}

export function useAdminCall(id: string | null) {
  return useQuery({
    queryKey: adminKeys.call(id),
    queryFn: () => httpClient.get<CallDetail>(`${base}/calls/${id}`),
    enabled: Boolean(id),
  });
}

export function useAdminClinics(params: Params) {
  return useQuery({
    queryKey: adminKeys.clinics(params),
    queryFn: () => httpClient.get<ClinicPage>(`${base}/clinics`, { params }),
    placeholderData: keepPreviousData,
  });
}

export function useClinicFunnel(range: RangeKey) {
  return useQuery({
    queryKey: adminKeys.funnel(range),
    queryFn: () => httpClient.get<Funnel>(`${base}/clinics/funnel`, { params: { range } }),
  });
}

export function useAdminClinic(id: string, range: RangeKey) {
  return useQuery({
    queryKey: adminKeys.clinic(id, range),
    queryFn: () => httpClient.get<ClinicDetail>(`${base}/clinics/${id}`, { params: { range } }),
    placeholderData: keepPreviousData,
  });
}

export function useClinicAction(id: string, range: RangeKey) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (action: ClinicAction) =>
      httpClient.post<ClinicDetail>(`${base}/clinics/${id}/actions`, action, { params: { range } }),
    onSuccess: (detail) => {
      queryClient.setQueryData(adminKeys.clinic(id, range), detail);
      queryClient.invalidateQueries({ queryKey: ['admin', 'clinics'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'command'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'audit'] });
    },
  });
}

export function useVoiceQuality(range: RangeKey) {
  return useQuery({
    queryKey: adminKeys.quality(range),
    queryFn: () => httpClient.get<VoiceQuality>(`${base}/voice-quality`, { params: { range } }),
    placeholderData: keepPreviousData,
  });
}

export function useCosts(range: RangeKey) {
  return useQuery({
    queryKey: adminKeys.costs(range),
    queryFn: () => httpClient.get<Costs>(`${base}/costs`, { params: { range } }),
    placeholderData: keepPreviousData,
  });
}

export function usePriceBook() {
  return useQuery({
    queryKey: adminKeys.prices,
    queryFn: () => httpClient.get<PriceBookResponse>(`${base}/costs/prices`),
  });
}

export function useAddPrice() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      provider: string;
      sku: string;
      unit: string;
      unit_price_usd: number;
      tier: 'free' | 'paid';
      included_per_month: number;
      effective_from: string;
      source_url?: string;
      note?: string;
      reason: string;
    }) => httpClient.post<ProviderPriceRow>(`${base}/costs/prices`, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: adminKeys.prices });
      queryClient.invalidateQueries({ queryKey: ['admin', 'costs'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'command'] });
    },
  });
}

export function useReprice() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { start_at: string; end_at: string; reason: string }) =>
      httpClient.post<{ repriced: number; still_unpriced: number }>(`${base}/costs/reprice`, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: adminKeys.prices });
      queryClient.invalidateQueries({ queryKey: ['admin', 'costs'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'command'] });
    },
  });
}

export function useStatements(months = 6) {
  return useQuery({
    queryKey: adminKeys.statements(months),
    queryFn: () => httpClient.get<StatementComparisonRow[]>(`${base}/costs/statements`, { params: { months } }),
  });
}

export function useAddStatement() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      provider: string;
      period_month: string;
      amount: number;
      currency: string;
      amount_usd: number;
      note?: string;
      reason: string;
    }) => httpClient.post(`${base}/costs/statements`, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin', 'costs', 'statements'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'command'] });
    },
  });
}

export function useSyncCosts() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { call_id?: string; reason: string }) => httpClient.post(`${base}/costs/sync`, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin', 'costs'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'call'] });
    },
  });
}

export function useResetCircuit() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ key, reason }: { key: string; reason: string }) =>
      httpClient.post<SystemHealth>(`${base}/health/circuits/${encodeURIComponent(key)}/reset`, { reason }),
    onSuccess: (health) => {
      queryClient.setQueryData(adminKeys.health, health);
      queryClient.invalidateQueries({ queryKey: ['admin', 'audit'] });
    },
  });
}

export function useInbox(params: Params) {
  return useQuery({
    queryKey: adminKeys.inbox(params),
    queryFn: () => httpClient.get<FeedbackPage>(`${base}/inbox`, { params }),
    placeholderData: keepPreviousData,
  });
}

export function useInboxDetail(id: string | null) {
  return useQuery({
    queryKey: adminKeys.inboxDetail(id),
    queryFn: () => httpClient.get<FeedbackDetail>(`${base}/inbox/${id}`),
    enabled: Boolean(id),
  });
}

export function useInboxUnread() {
  return useQuery({
    queryKey: adminKeys.unread,
    queryFn: () => httpClient.get<{ count: number }>(`${base}/inbox/unread`),
    refetchInterval: 60_000,
  });
}

export function useUpdateFeedback() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      ...body
    }: {
      id: string;
      status?: FeedbackItem['status'];
      priority?: FeedbackItem['priority'];
      assignee_id?: string | null;
      reason?: string;
    }) => httpClient.patch<FeedbackItem>(`${base}/inbox/${id}`, body),
    onSuccess: (_, vars) => {
      queryClient.invalidateQueries({ queryKey: ['admin', 'inbox'] });
      queryClient.invalidateQueries({ queryKey: adminKeys.inboxDetail(vars.id) });
      queryClient.invalidateQueries({ queryKey: adminKeys.unread });
      queryClient.invalidateQueries({ queryKey: ['admin', 'command'] });
    },
  });
}

export function useReplyFeedback() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: { id: string; body: string; internal: boolean; resolve?: boolean }) =>
      httpClient.post<FeedbackDetail>(`${base}/inbox/${id}/messages`, body),
    onSuccess: (detail) => {
      queryClient.setQueryData(adminKeys.inboxDetail(detail.item.id), detail);
      queryClient.invalidateQueries({ queryKey: ['admin', 'inbox'] });
      queryClient.invalidateQueries({ queryKey: adminKeys.unread });
      queryClient.invalidateQueries({ queryKey: ['admin', 'command'] });
    },
  });
}

export function useBulkFeedback() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { ids: string[]; status?: FeedbackItem['status']; assignee_id?: string | null; reason: string }) =>
      httpClient.post<{ updated: number }>(`${base}/inbox/bulk`, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin', 'inbox'] });
      queryClient.invalidateQueries({ queryKey: adminKeys.unread });
      queryClient.invalidateQueries({ queryKey: ['admin', 'command'] });
    },
  });
}

export function useAudit(params: Params) {
  return useQuery({
    queryKey: adminKeys.audit(params),
    queryFn: () => httpClient.get<AuditPage>(`${base}/audit`, { params }),
    placeholderData: keepPreviousData,
  });
}

export function useDataOverview(range: RangeKey) {
  return useQuery({
    queryKey: adminKeys.data(range),
    queryFn: () => httpClient.get<DataOverview>(`${base}/data`, { params: { range } }),
  });
}

export function useAdminSearch(q: string) {
  const term = q.trim();
  return useQuery({
    queryKey: adminKeys.search(term),
    queryFn: () => httpClient.get<{ hits: SearchHit[] }>(`${base}/search`, { params: { q: term } }),
    enabled: term.length >= 2,
    placeholderData: keepPreviousData,
    staleTime: 10_000,
  });
}
