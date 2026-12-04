import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCAN = [
    ROOT / "apps/api/app",
    ROOT / "apps/api/scripts",
    ROOT / "apps/api/tests",
    ROOT / "apps/web/src",
    ROOT / "apps/web/e2e",
    ROOT / "apps/web/tests",
    ROOT / "docs",
]
SKIP = {Path(__file__).resolve()}

BANNED = [
    "call_logs",
    "voice_call_turns",
    "voice_workflow_checkpoints",
    "voice_mutation_operations",
    "outbox_events",
    "voice_recording_chunks",
    "voice_credit_grants",
    "voice_token_rate_limits",
    "clinic_memberships",
    "doctor_schedules",
    "schedule_overrides",
    "clinic_closures",
    "visit_events",
    "visit_vitals",
    "prescription_items",
    "system_audit_logs",
    "demo_sessions",
    "demo_events",
    "demo_call_attempts",
    "VoiceCallTurn",
    "VoiceWorkflowCheckpoint",
    "VoiceMutationOperation",
    "OutboxEvent",
    "VoiceRecordingChunk",
    "ClinicMembership",
    "DoctorSchedule",
    "ScheduleOverride",
    "VisitEvent",
    "VisitVitals",
    "PrescriptionItem",
    "SystemAuditLog",
    "VoiceCallSession",
    "queue_state",
    "encounter_state",
    "token_number",
    "display_token",
    "token_prefix",
    "shift_type",
    "consultation_started_at",
    "consultation_ended_at",
    "actual_duration_seconds",
    "checked_in_at",
    "checked_in_by",
    "booking_metadata",
    "appointment_timezone",
    "booking_settings",
    "weekly_schedule",
    "authorized_staff",
    "voice_ai_settings",
    "max_staff_members",
    "subscription_tier",
    "recent_diagnosis",
    "medical_history",
    "is_superadmin",
]
PATTERN = re.compile(r"\b(" + "|".join(map(re.escape, BANNED)) + r")\b")
EXTS = {".py", ".ts", ".tsx", ".sql", ".mjs", ".md"}


def test_no_removed_schema_names():
    hits = []
    for base in SCAN:
        for path in base.rglob("*"):
            if path.suffix not in EXTS or path.resolve() in SKIP or "node_modules" in path.parts:
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if m := PATTERN.search(line):
                    hits.append(f"{path.relative_to(ROOT)}:{n}: {m.group(0)}")
    assert not hits, "Removed schema names are referenced:\n" + "\n".join(hits)
