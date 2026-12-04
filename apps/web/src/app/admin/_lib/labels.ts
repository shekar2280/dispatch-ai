export type OutcomeGroup = 'booked' | 'handled' | 'transferred' | 'failed' | 'none';

export const OUTCOME_GROUPS: { key: OutcomeGroup; label: string; color: string }[] = [
  { key: 'booked', label: 'Booked', color: '#1F8A5F' },
  { key: 'handled', label: 'Handled', color: '#3E6FD0' },
  { key: 'transferred', label: 'Transferred', color: '#B98A2C' },
  { key: 'failed', label: 'Failed', color: '#C8433A' },
  { key: 'none', label: 'No outcome', color: '#CFC9BF' },
];

export const OUTCOME_COLOR: Record<OutcomeGroup, string> = Object.fromEntries(
  OUTCOME_GROUPS.map((g) => [g.key, g.color]),
) as Record<OutcomeGroup, string>;

export function outcomeGroup(outcome: string | null | undefined): OutcomeGroup {
  switch (outcome) {
    case 'booking':
      return 'booked';
    case 'inquiry':
    case 'cancel':
    case 'emergency':
      return 'handled';
    case 'transferred':
      return 'transferred';
    case 'failed':
    case 'other':
      return 'failed';
    default:
      return 'none';
  }
}

export const OUTCOME_LABEL: Record<string, string> = {
  booking: 'Booked',
  inquiry: 'Inquiry',
  cancel: 'Cancelled',
  emergency: 'Emergency',
  transferred: 'Transferred',
  other: 'Task failed',
  failed: 'Failed',
  no_outcome: 'No outcome',
};

export function outcomeLabel(outcome: string | null | undefined): string {
  return outcome ? OUTCOME_LABEL[outcome] ?? outcome : 'No outcome';
}

export const FLAG_LABEL: Record<string, string> = {
  system_failure: 'System failure',
  conversation_issue: 'Conversation issue',
  task_failed: 'Task failed',
  slow_turns: 'Slow turns',
  provider_errors: 'Provider errors',
  quality_events: 'Quality events',
};

export const END_REASON_LABEL: Record<string, string> = {
  completed: 'Completed',
  caller_disconnected: 'Caller hung up',
  simulator_ended: 'Simulator ended',
  caller_abandoned: 'Caller left (reported by browser)',
  line_busy: 'Line busy',
  stt_failure: 'Speech recognition failed',
  tts_failure: 'Voice output failed',
  tts_budget_exhausted: 'Voice character budget exhausted',
  provider_limit: 'LLM provider limit',
  provider_unavailable: 'LLM provider unavailable',
  service_unavailable: 'Service unavailable',
  allowance_window_closed: 'Closed by reconciler',
  twilio_failed: 'Phone carrier failed',
  twilio_no_answer: 'No answer',
  twilio_busy: 'Line busy',
  twilio_canceled: 'Caller cancelled',
  idle_timeout: 'Caller went silent',
  time_limit: 'Reached call time limit',
  unintelligible_first_turn: 'Could not understand caller',
  silence_timeout: 'Silence timeout',
  unsupported_language: 'Unsupported language',
  disambig_give_up: 'Could not identify patient',
  language_limit: 'Language limit',
  unknown: 'Not recorded',
};

export function endReasonLabel(reason: string | null | undefined): string {
  if (!reason) return 'Not recorded';
  return END_REASON_LABEL[reason] ?? reason.replace(/_/g, ' ');
}

export const STATE_META: Record<string, { label: string; tone: Tone; rule: string }> = {
  active: { label: 'Active', tone: 'good', rule: 'Took a call in the last 7 days' },
  quiet: { label: 'Quiet', tone: 'warn', rule: 'No call in 7 days, staff still around' },
  setting_up: { label: 'Setting up', tone: 'info', rule: 'No calls yet' },
  dormant: { label: 'Dormant', tone: 'bad', rule: 'No calls or sign-ins for 30 days' },
  deleting: { label: 'Deleting', tone: 'muted', rule: 'Scheduled for permanent deletion' },
};

export const CHECK_LABEL: Record<string, string> = {
  voice_number: 'Inbound voice number',
  weekly_hours: 'Opening hours',
  doctor: 'Active doctor',
  subscription: 'Subscription status',
  minutes: 'Voice minutes left',
  invitations: 'Pending invitations',
};

export const FUNNEL_LABEL: Record<string, string> = {
  signed_up: 'Signed up',
  hours_set: 'Set opening hours',
  doctor_added: 'Added a doctor',
  number_assigned: 'Got a voice number',
  first_call: 'First call',
  first_booking: 'First voice booking',
};

export const STAGE_LABEL: Record<string, string> = {
  stt_latency_ms: 'Speech to text',
  eou_delay_ms: 'End of turn',
  llm_latency_ms: 'LLM first token',
  tts_latency_ms: 'Voice first audio',
  total_latency_ms: 'Total response',
};

export const JOB_LABEL: Record<string, string> = {
  reconciliation: 'Stale call reconciler',
  retention_sweep: 'Recording retention sweep',
  deletion_sweep: 'Account deletion sweep',
};

export const DEPENDENCY_LABEL: Record<string, string> = {
  database: 'Postgres',
  redis: 'Redis',
  livekit: 'LiveKit',
  twilio: 'Twilio',
  deepgram: 'Deepgram',
  llm: 'LLM providers',
};

export const PULSE_LABEL: Record<string, { label: string; higherIsBetter: boolean }> = {
  calls: { label: 'Calls', higherIsBetter: true },
  minutes: { label: 'Minutes billed', higherIsBetter: true },
  bookings: { label: 'Voice bookings', higherIsBetter: true },
  booking_rate: { label: 'Booking rate', higherIsBetter: true },
  failure_rate: { label: 'Failure rate', higherIsBetter: false },
  active_clinics: { label: 'Clinics with calls', higherIsBetter: true },
};

export const ACTION_LABEL: Record<string, string> = {
  grant_minutes: 'Granted minutes',
  set_plan: 'Changed plan',
  set_status: 'Changed status',
  set_user_active: 'Changed team access',
  revoke_invitation: 'Revoked invitation',
  cancel_deletion: 'Cancelled deletion',
  reset_circuit: 'Reset provider circuit',
  update_feedback: 'Updated inbox item',
  set_voice_minutes: 'Set voice minutes',
};

export const CATEGORY_LABEL: Record<string, string> = {
  bug: 'Bug',
  help: 'Help',
  feature: 'Feature request',
  feedback: 'Feedback',
  review: 'Review',
};

export type Tone = 'good' | 'warn' | 'bad' | 'info' | 'muted';
