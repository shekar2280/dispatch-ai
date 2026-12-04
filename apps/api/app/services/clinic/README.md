# Clinic domain package

This directory owns the clinic-facing business logic that the web dashboard,
the Twilio inbound webhook, and the voice agent (via its adapter) all share:
appointments, patients, scheduling, billing, staff, organization settings,
demo-mode behavior.

The sibling packages `app/services/appointments/`, `app/services/patients/`,
`app/services/billing/`, and `app/services/demo/` are also part of this
domain; the split is historical and will be consolidated in Phase 2.

## Rules of engagement

### 1. Clinic MUST NOT import voice

Allowed imports from this package:

- `app.models.*`
- `app.schemas.*`
- `app.core.*`
- `app.services.infra.*` — shared infrastructure (outbox, redis, storage,
  audit, llm_client).

**Not allowed**: importing `app.services.voice.*` or `app.services.audio.*`
anywhere in this package. If the clinic dashboard needs to display voice
state (e.g. live call list, TTS voice catalog), the voice side exposes it
as a thin read-model, or the data is read directly from the database /
cache without crossing a Python import boundary.

One current violation: `app/services/clinic/team.py` imports
`app.services.voice.call_session.invalidate_specialties_cache` — this is a
cross-domain cache-busting call that should be replaced with a Redis pub/sub
event. Flagged for Phase 2.

### 2. Tenant scoping is non-negotiable

Every service function that reads or writes clinic data takes `org_id` and
scopes every query by it. Never trust a UUID from an LLM tool argument
without re-checking the active call's `org_id` server-side. The gate for
this on HTTP is `Depends(get_current_tenant_org)` in `app/core/security.py`.
On the voice side, `authorize_booking` and `_verify_patient` pull `org_id`
from the active `CallLog` row, not from the LLM.

### 3. Durable state lives in Postgres, not in-memory

`in-memory caches` under `app.services.infra.redis_cache` are convenience,
not source of truth. A clinic operation that must survive a worker restart
(booking, cancellation, reschedule, payment) always commits to Postgres
first and emits an outbox event for anyone else who needs to know.

## Package map

```
services/
  appointments/   Booking, encounter, queue, schedule — core clinic logic
  patients/       Patient CRUD, notes, context
  billing/        Payment, voice quota
  clinic/         Config, dashboard aggregates, organization, team
  demo/           Public demo access + maintenance
  telephony/      Twilio + LiveKit token services
  infra/          Shared infrastructure (outbox, redis, storage, audit)
```

## Known Phase 2 work (not yet done)

- `services/appointments/booking.py` is 1,802 lines — needs splitting into
  `booking.py` (commits), `slots.py` (availability), `capacity.py`
  (capacity ledger), `doctors.py` (selection + live status).
- ~~`clinic_dashboard.router` is dual-mounted under `/appointments/*` and
  `/clinic/*`~~ — fixed in Phase 2. The router is now split into
  `api/v1/clinic/dashboard.py` (non-staff, mounted inside `appointments.router`
  at `/appointments/*`) and `api/v1/clinic/staff.py` (staff-only, mounted at
  `/clinic/*`). Each router is mounted exactly once.
- `app/api/v1/organization.py` has double-decorated routes for every
  `/me/*` + `/{org_id}/*` pair, doubling the OpenAPI schema. Collapse
  these or move the admin cross-org variants under `/admin/orgs/*`.
- `services/infra/` is a grab-bag of eight unrelated modules — needs
  reorganization into `cache/`, `storage/`, `messaging/`, `observability/`,
  `llm/` subpackages.
- `app/services/clinic/team.py` imports a voice cache invalidator — convert
  to a pub/sub event to remove the only clinic→voice import.
- `POST /appointments/expire-rollover-priority` — no visible scheduler;
  verify production cron and delete the route if unused.
