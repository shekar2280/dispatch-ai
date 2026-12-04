from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

RangeKey = Literal["24h", "7d", "30d"]
Severity = Literal["critical", "warning", "info"]
OverallStatus = Literal["ok", "degraded", "down"]
ClinicState = Literal["active", "quiet", "setting_up", "dormant", "deleting"]


class UsageCostRow(BaseModel):
    id: UUID
    call_id: UUID | None = None
    org_id: UUID | None = None
    occurred_at: datetime
    provider: str
    component: str
    sku: str
    unit: str
    quantity: float
    unit_price_usd: float | None = None
    amount: float | None = None
    currency: str | None = None
    amount_usd: float | None = None
    source: str
    status: str
    provider_ref: str
    attempts: int = 0
    fx_missing: bool = False


class CallRow(BaseModel):
    id: UUID
    org_id: UUID
    org_name: str
    caller_phone: str
    channel: Literal["phone", "web"]
    started_at: datetime
    ended_at: datetime | None = None
    live: bool = False
    duration_seconds: int = 0
    billed_seconds: int | None = None
    outcome: str | None = None
    end_reason: str | None = None
    worst_turn_ms: int | None = None
    flags: list[str] = Field(default_factory=list)
    has_recording: bool = False


class CallPage(BaseModel):
    items: list[CallRow]
    total: int
    limit: int
    offset: int


class TranscriptTurn(BaseModel):
    role: str
    text: str
    at: str | None = None


class LatencyTurn(BaseModel):
    speech_id: str
    stt_latency_ms: int | None = None
    eou_delay_ms: int | None = None
    llm_latency_ms: int | None = None
    tts_latency_ms: int | None = None
    total_latency_ms: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LlmRequest(BaseModel):
    request_id: str | None = None
    provider: str | None = None
    model: str | None = None
    workflow_stage: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int | None = None
    status: str | None = None
    is_retry: bool = False
    tool_names: list[str] = Field(default_factory=list)


class ProviderError(BaseModel):
    category: str | None = None
    recoverable: bool = False
    status_code: int | None = None
    sanitized_message: str | None = None


class CallDetail(CallRow):
    reserved_seconds: int | None = None
    summary: str | None = None
    appointment_id: UUID | None = None
    transferred_at: datetime | None = None
    transcript: list[TranscriptTurn] = Field(default_factory=list)
    recording_url: str | None = None
    audio_purged: bool = False
    latency_turns: list[LatencyTurn] = Field(default_factory=list)
    llm_requests: list[LlmRequest] = Field(default_factory=list)
    provider_errors: list[ProviderError] = Field(default_factory=list)
    quality_events: list[dict] = Field(default_factory=list)
    disconnect_reason: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_lines: list[UsageCostRow] = Field(default_factory=list)
    cost_status: str = "pending"
    total_cost_usd: float = 0.0
    language: str | None = None
    twilio_call_sid: str | None = None
    twilio_child_sid: str | None = None
    has_telemetry: bool = False
    latency_targets_ms: dict[str, int]


class PulseMetric(BaseModel):
    key: str
    value: float
    previous: float
    unit: Literal["count", "minutes", "percent"]


class SwitchboardTick(BaseModel):
    id: UUID
    org_name: str
    started_at: datetime
    duration_seconds: int
    outcome: str | None = None
    live: bool = False
    flagged: bool = False


class OutcomeBucket(BaseModel):
    at: datetime
    booking: int = 0
    inquiry: int = 0
    transferred: int = 0
    emergency: int = 0
    cancel: int = 0
    failed: int = 0
    no_outcome: int = 0


class AttentionItem(BaseModel):
    kind: str
    severity: Severity
    title: str
    detail: str
    href: str
    at: datetime | None = None


class Capacity(BaseModel):
    live_calls: int
    max_concurrent_global: int
    seconds_today: int
    daily_seconds_cap: int
    voice_enabled: bool


class CommandCenter(BaseModel):
    range: RangeKey
    window_start: datetime
    window_end: datetime
    bucket: Literal["hour", "day"]
    status: OverallStatus
    status_reasons: list[str]
    capacity: Capacity
    pulse: list[PulseMetric]
    switchboard: list[SwitchboardTick]
    switchboard_truncated: bool = False
    outcomes: list[OutcomeBucket]
    attention: list[AttentionItem]


class SetupCheck(BaseModel):
    key: str
    ok: bool
    blocking: bool
    detail: str


class ClinicRow(BaseModel):
    id: UUID
    name: str
    city: str | None = None
    country_code: str | None = None
    plan: str
    status: str
    state: ClinicState
    voice_minutes: int
    voice_seconds_used: int
    calls_in_window: int
    last_call_at: datetime | None = None
    last_sign_in_at: datetime | None = None
    created_at: datetime | None = None
    failing_checks: int = 0


class ClinicPage(BaseModel):
    items: list[ClinicRow]
    total: int
    state_counts: dict[str, int]
    plan_counts: dict[str, int]


class FunnelStep(BaseModel):
    key: str
    count: int
    stuck: list[dict] = Field(default_factory=list)


class Funnel(BaseModel):
    range: RangeKey
    steps: list[FunnelStep]


class TeamMember(BaseModel):
    id: UUID
    email: str
    full_name: str
    role: str | None = None
    is_active: bool
    is_platform_admin: bool
    last_sign_in_at: datetime | None = None


class PendingInvite(BaseModel):
    id: UUID
    email: str
    role: str
    expires_at: datetime
    expired: bool


class FeedbackItem(BaseModel):
    id: UUID
    org_id: UUID | None = None
    org_name: str | None = None
    user_email: str | None = None
    user_name: str | None = None
    category: str
    rating: int | None = None
    subject: str | None = None
    message: str
    page: str | None = None
    status: str
    priority: str = "normal"
    assignee_id: UUID | None = None
    assignee_name: str | None = None
    assignee_email: str | None = None
    call_id: UUID | None = None
    context: dict = Field(default_factory=dict)
    last_activity_at: datetime | None = None
    awaiting: str = "admin"
    clinic_unread: bool = False
    resolved_at: datetime | None = None
    created_at: datetime


class FeedbackMessageItem(BaseModel):
    id: UUID
    feedback_id: UUID
    author_user_id: UUID | None = None
    author_name: str | None = None
    author_kind: str
    body: str
    internal: bool = False
    created_at: datetime


class FeedbackDetail(BaseModel):
    item: FeedbackItem
    messages: list[FeedbackMessageItem] = Field(default_factory=list)
    clinic: dict | None = None
    call: CallRow | None = None


class AdminActionItem(BaseModel):
    id: UUID
    actor_email: str
    action: str
    target_type: str
    target_id: str | None = None
    org_id: UUID | None = None
    org_name: str | None = None
    reason: str
    before: dict
    after: dict
    created_at: datetime


class ClinicUsage(BaseModel):
    voice_minutes: int
    voice_seconds_used: int
    calls_in_window: int
    outcomes: dict[str, int]
    booking_rate: float
    cost_usd: float
    series: list[OutcomeBucket]


class ClinicDetail(BaseModel):
    id: UUID
    name: str
    phone: str | None = None
    city: str | None = None
    country_code: str | None = None
    timezone: str
    currency_code: str
    inbound_voice_number: str | None = None
    specialty: str | None = None
    created_at: datetime | None = None
    deleted_at: datetime | None = None
    purge_after: datetime | None = None
    plan: str
    status: str
    state: ClinicState
    checks: list[SetupCheck]
    usage: ClinicUsage
    team: list[TeamMember]
    invitations: list[PendingInvite]
    recent_calls: list[CallRow]
    feedback: list[FeedbackItem]
    actions: list[AdminActionItem]


class ClinicActionRequest(BaseModel):
    action: Literal[
        "grant_minutes",
        "set_plan",
        "set_status",
        "set_user_active",
        "revoke_invitation",
        "cancel_deletion",
    ]
    reason: str = Field(..., min_length=3, max_length=500)
    minutes: int | None = Field(default=None, ge=1, le=100_000)
    plan: Literal["free", "starter", "pro"] | None = None
    status: Literal["trialing", "active", "past_due", "cancelled"] | None = None
    user_id: UUID | None = None
    active: bool | None = None
    invitation_id: UUID | None = None


class Percentiles(BaseModel):
    samples: int = 0
    p50: float | None = None
    p95: float | None = None
    p99: float | None = None
    target_ms: int | None = None
    within_target_pct: float | None = None


class LatencyPoint(BaseModel):
    at: datetime
    p50: float | None = None
    p95: float | None = None
    samples: int = 0


class ModelBreakdown(BaseModel):
    provider: str
    model: str
    requests: int
    p50_ms: float | None = None
    p95_ms: float | None = None
    prompt_tokens: int
    cached_tokens: int = 0
    completion_tokens: int
    thinking_tokens: int = 0
    actual_usd: float = 0.0
    retries: int
    cancelled: int


class VoiceQuality(BaseModel):
    range: RangeKey
    bucket: Literal["hour", "day"]
    calls: int
    calls_with_telemetry: int
    stages: dict[str, Percentiles]
    total_series: list[LatencyPoint]
    outcomes: dict[str, int]
    rates: dict[str, float]
    end_reasons: list[dict]
    languages: dict[str, int] = Field(default_factory=dict)
    quality_events: dict[str, int] = Field(default_factory=dict)
    models: list[ModelBreakdown]
    worst_calls: list[CallRow]
    prompt_tokens: int
    completion_tokens: int


class CostBucket(BaseModel):
    at: datetime
    telephony: float = 0.0
    sip: float = 0.0
    stt: float = 0.0
    tts: float = 0.0
    llm: float = 0.0
    agent: float = 0.0


class CostBySource(BaseModel):
    provider_reported: float = 0.0
    metered: float = 0.0
    unpriced_quantity_rows: int = 0


class ProviderCostRow(BaseModel):
    provider: str
    component: str
    sku: str
    quantity: float
    unit: str
    actual_usd: float
    source_mix: dict[str, float] = Field(default_factory=dict)


class UnitEconomics(BaseModel):
    per_call: float | None = None
    per_billed_minute: float | None = None
    per_voice_booking: float | None = None
    per_active_clinic: float | None = None


class CostCoverage(BaseModel):
    calls: int = 0
    final: int = 0
    partial: int = 0
    pending: int = 0
    not_applicable: int = 0


class ClinicCost(BaseModel):
    org_id: UUID
    org_name: str
    plan: str
    calls: int
    actual_usd: float


class Headroom(BaseModel):
    key: str
    label: str
    used: int
    limit: int
    window: Literal["minute", "day"]


class Costs(BaseModel):
    range: RangeKey
    bucket: Literal["hour", "day"]
    actual_usd: float
    list_value_usd: float
    previous_actual_usd: float
    by_source: CostBySource
    by_provider: list[ProviderCostRow]
    series: list[CostBucket]
    unit_economics: UnitEconomics
    coverage: CostCoverage
    pending_oldest_minutes: int | None = None
    top_clinics: list[ClinicCost]
    non_call_usd: float
    headroom: list[Headroom]


class ProviderPriceRow(BaseModel):
    id: UUID
    provider: str
    sku: str
    unit: str
    unit_price_usd: float
    included_per_month: float
    tier: str
    effective_from: datetime
    effective_to: datetime | None = None
    source_url: str | None = None
    note: str | None = None
    created_at: datetime


class UnpricedSku(BaseModel):
    provider: str
    sku: str
    unit: str
    rows: int


class PriceBookResponse(BaseModel):
    prices: list[ProviderPriceRow]
    unpriced_skus: list[UnpricedSku]


class PriceCreateRequest(BaseModel):
    provider: str = Field(..., min_length=1, max_length=60)
    sku: str = Field(..., min_length=1, max_length=120)
    unit: Literal[
        "input_token",
        "cached_input_token",
        "output_token",
        "thinking_token",
        "audio_second",
        "character",
        "minute",
    ]
    unit_price_usd: float = Field(..., ge=0)
    tier: Literal["free", "paid"] = "paid"
    included_per_month: float = Field(default=0, ge=0)
    effective_from: datetime
    source_url: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class RepriceRequest(BaseModel):
    start_at: datetime
    end_at: datetime
    reason: str = Field(..., min_length=3, max_length=500)


class StatementComparisonRow(BaseModel):
    provider: str
    period_month: date
    ledger_usd: float
    api_usd: float | None = None
    manual_usd: float | None = None
    statement_usd: float | None = None
    statement_source: str | None = None
    variance_usd: float | None = None
    variance_pct: float | None = None


class StatementCreateRequest(BaseModel):
    provider: str = Field(..., min_length=1, max_length=60)
    period_month: date
    amount: float
    currency: str = Field(default="USD", min_length=3, max_length=10)
    amount_usd: float
    note: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class CostSyncRequest(BaseModel):
    call_id: UUID | None = None
    reason: str = Field(..., min_length=3, max_length=500)


class CircuitState(BaseModel):
    key: str
    state: str
    failure_count: int = 0
    retry_after: float | None = None


class JobRun(BaseModel):
    name: str
    interval_seconds: int
    last_run_at: datetime | None = None
    ok: bool | None = None
    duration_ms: int | None = None
    processed: int | None = None
    error: str | None = None
    overdue: bool


class Dependency(BaseModel):
    key: str
    ok: bool
    detail: str
    latency_ms: int | None = None
    error_type: str | None = None


class SystemHealth(BaseModel):
    status: OverallStatus
    reasons: list[str]
    checked_at: datetime
    dependencies: list[Dependency]
    circuits: list[CircuitState]
    capacity: Capacity
    max_concurrent_per_org: int
    admission_rejections: dict[str, int]
    database_pool: dict
    jobs: list[JobRun]


class FeedbackPage(BaseModel):
    items: list[FeedbackItem]
    total: int
    counts: dict[str, int]


class FeedbackUpdateRequest(BaseModel):
    status: Literal["new", "open", "waiting_on_clinic", "resolved"] | None = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    assignee_id: UUID | None = None
    reason: str | None = Field(default=None, max_length=500)


class FeedbackReplyRequest(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)
    internal: bool = False
    resolve: bool = False


class FeedbackBulkRequest(BaseModel):
    ids: list[UUID] = Field(..., min_length=1)
    status: Literal["new", "open", "waiting_on_clinic", "resolved"] | None = None
    assignee_id: UUID | None = None
    reason: str = Field(..., min_length=3, max_length=500)


class AuditPage(BaseModel):
    items: list[AdminActionItem]
    total: int


class PlatformAdmin(BaseModel):
    id: UUID
    email: str
    full_name: str
    last_sign_in_at: datetime | None = None


class DeletionQueueItem(BaseModel):
    org_id: UUID
    org_name: str
    deleted_at: datetime | None = None
    purge_after: datetime


class DataOverview(BaseModel):
    admins: list[PlatformAdmin]
    deletion_queue: list[DeletionQueueItem]
    recordings_purged_in_window: int
    transcripts_retention_days: int
    audio_retention_days: int
    retention_job: JobRun | None = None


class SearchHit(BaseModel):
    kind: Literal["clinic", "user", "call"]
    id: str
    title: str
    subtitle: str
    href: str


class SearchResult(BaseModel):
    hits: list[SearchHit]


class CircuitResetRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)
