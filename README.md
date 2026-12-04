# Dispatch AI

[![CI](https://github.com/shekar2280/dispatch-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/shekar2280/dispatch-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Multi-tenant clinic operations platform with appointment scheduling, fair patient queues, billing & PDF receipts, and a multilingual AI voice receptionist with live reception handoff.

**Live demo:** [dispatch-ai-clinic.vercel.app](https://dispatch-ai-clinic.vercel.app)

Built with Next.js 15, FastAPI, PostgreSQL, Supabase, Redis, and LiveKit Agents.

## Capabilities

| Area | Functionality |
| --- | --- |
| Appointments | Scheduled bookings, walk-ins, rescheduling, cancellations, and capacity checks |
| Front desk | Patient check-in, visit queues, consultation status, and end-of-day rollover |
| Patient records | Patient profiles, visit history, and clinician notes with role-based access |
| Billing | Partial payments, outstanding balances, payment receipts, and revenue reporting |
| Voice reception | Telephone intake, booking confirmation, call transcripts, and private recording playback |
| Clinic administration | Weekly clinic schedule, special hours and closures, staff permissions, and voice usage settings |

## Architecture

The application consists of a Next.js dashboard, a FastAPI backend, and a separate LiveKit voice worker. Supabase provides authentication, PostgreSQL, and private object storage. Redis supports caching and voice coordination.

```mermaid
flowchart LR
    Browser[Next.js dashboard] -->|Sign in| Auth[Supabase Auth]
    Browser -->|Bearer token| API[FastAPI]
    API -->|Verify identity| Auth
    API -->|Clinic-scoped operations| DB[(PostgreSQL)]
    API <--> Redis[(Redis)]
    API -->|Signed recording URLs| Storage[Private object storage]
    Caller[Caller] --> Twilio[Twilio]
    Twilio --> LiveKit[LiveKit rooms]
    LiveKit <--> Worker[Voice worker]
    Worker <--> Providers[Speech and language providers]
    Worker -->|Bookings and call events| DB
    Worker <--> Redis
    Worker -->|Recordings| Storage
```

### Engineering highlights

- **Booking consistency & fair queues.** PostgreSQL transaction advisory locks (`pg_advisory_xact_lock`) and opening-hours/closure enforcement coordinate concurrent bookings. The clinic queue prioritizes previous-day carry-overs, slots on-time arrivals within a 15-minute window, and orders walk-ins and late arrivals by arrival time.
- **Tenant isolation & RBAC.** Every API route verifies clinic membership and role (`doctor`, `receptionist`, `platform_admin`) server-side—redacting clinical notes, vitals, prescriptions, transcripts, and call audio for non-clinicians—backed by PostgreSQL row-level security (RLS).
- **Idempotent payments & PDF receipts.** Payment settlement locks the appointment row with `FOR UPDATE` and deduplicates retries via unique `(appointment_id, idempotency_key)` constraints, with server-generated A4 PDF receipts.
- **Voice booking consent & language lock.** Voice tools validate booking actions server-side, offer free time ranges instead of raw slot dumps, lock caller language mid-call with script/acoustic detection, and track explicit confirmation before committing.
- **Live reception handoff.** When a caller requests a human, speaks an unsupported language, or hits repeated booking/provider failures, the worker opens a transfer dock in the clinic dashboard with a 3-point call summary and atomic Redis lock on `/api/v1/calls/{id}/join`.
- **Private recordings.** Call audio is stored in a private bucket, served via 300-second signed URLs, and purged automatically after retention expiry.

### Technology

| Layer | Stack |
| --- | --- |
| Frontend | Next.js 15, React 19, TypeScript, Tailwind CSS |
| Client state | TanStack Query |
| Backend | FastAPI, Pydantic, SQLAlchemy, asyncpg |
| Data and identity | PostgreSQL, Supabase Auth, Supabase Storage, Redis |
| Voice | LiveKit Agents, Twilio, Deepgram, Gemini/Groq |
| Testing | pytest (unit, PostgreSQL integration, API end-to-end), Vitest, Playwright |
| Deployment | Docker Compose, Vercel, Render |

## Repository structure

```text
apps/
  api/
    app/
      services/voice/  LiveKit worker, prompts, and conversation tools
      api/v1/          REST, WebSocket, and telephony endpoints
      core/            Configuration, authentication, and infrastructure setup
      models/          SQLAlchemy models
      schemas/         Request and response contracts
      services/        Clinic, booking, billing, patient, and voice logic
    scripts/           Storage setup, demo seeder, and prompt rendering
    tests/             unit/, integration/ and e2e/ test layers
  web/
    src/app/           Authentication, landing page, and clinic dashboard
    src/components/    Shared UI and context providers
    src/lib/           API transport and Supabase clients
    tests/unit/        Vitest component, hook, and client tests
    e2e/               Playwright suite and the local test stack
supabase/
  migrations/          Database schema, the single source of truth
docs/                  Architecture and voice call design notes
.github/               CI, Dependabot, and contribution guidelines
docker-compose.yml     Local application services
render.yaml            API and voice worker deployment configuration
```

## Local development

### Prerequisites

- Node.js 22 and Python 3.12
- Docker (for local Supabase, Redis, and the Compose stack)
- A Supabase project for hosted environments
- Provider credentials for voice features, if enabled

### Configure the application

1. Copy `.env.example` to `.env` at the repository root and supply your development configuration.
2. Create the database from [`supabase/migrations`](supabase/migrations): run `npm run db:start` for a local Supabase stack, or `npx supabase link` and `npx supabase db push` for a hosted project. See the [database guide](supabase/README.md).
3. Enable Supabase email/password authentication and allow `http://localhost:3000/auth/callback` as a redirect URL. Create clinic accounts through the application signup flow.
4. For dashboard-only development, set `VOICE_ENABLED=false`. Configure the provider variables in `.env.example` when enabling voice.

| Variable | Purpose |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase project URL for the browser |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase public key; a publishable-key alternative is also supported |
| `NEXT_PUBLIC_API_BASE_URL` | API URL accessible from the browser |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Server-side Supabase access |
| `DATABASE_URL` | PostgreSQL connection string using `postgresql+asyncpg://` |
| `ADMIN_SECRET_KEY` | Random server-side administrative secret |
| `ALLOWED_ORIGINS` | Comma-separated frontend origins |
| `REDIS_URL` | Redis connection string; supplied automatically by Compose |
| `PUBLIC_API_URL` | Public HTTPS URL of the API; required for Twilio webhooks and call-status callbacks |

Keep `.env` files private. Only browser-safe values belong in `NEXT_PUBLIC_*` variables.

### Run with Docker

From the repository root:

```sh
docker compose up --build
```

| Service | Address |
| --- | --- |
| Dashboard | http://localhost:3000 |
| API documentation | http://localhost:8000/docs |
| Process health | http://localhost:8000/health |

Compose starts Redis, the API, the voice worker, and the dashboard. Supabase remains an external dependency. Use a database hostname reachable from the containers; `localhost` inside a container refers to that container.

To stop the stack:

```sh
docker compose down
```

### Run services individually

Create and activate a virtual environment, then install dependencies from the repository root:

```sh
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` on macOS/Linux.

```sh
python -m pip install -r apps/api/requirements-dev.txt
npm --prefix apps/web ci
```

Copy the root `.env` to `apps/api/.env`. Create `apps/web/.env.local` with the three `NEXT_PUBLIC_*` variables from the table above. Start Redis and set `REDIS_URL` in the API environment.

Start the API from `apps/api`:

```sh
python -m uvicorn app.main:app --reload
```

In a separate terminal, start the dashboard from the repository root:

```sh
npm run dev:web
```

## Testing

| Layer | Command | What it runs against |
| --- | --- | --- |
| API unit | `npm run test:api` | Mocks and in-memory SQLite; no network |
| API integration and end-to-end | `TEST_DATABASE_URL=… TEST_REDIS_URL=… npm run test:api` | A disposable PostgreSQL database built from `supabase/migrations`, and Redis |
| Web unit | `npm run test:web` | Vitest, React Testing Library, and MSW |
| Browser end-to-end | `npm run db:start`, then `npm run test:e2e` | Local Supabase, the real API, and a production web build |

Database-backed API tests are skipped unless `TEST_DATABASE_URL` points at a local database whose name contains `test`; the suite drops and rebuilds its schema. CI sets `REQUIRE_DATABASE_TESTS=1`, so a missing database fails the run instead of skipping it.

The browser suite creates its own clinics and staff through the real sign-up, onboarding, and invitation APIs, then drives the dashboard as a doctor, a receptionist, a second clinic, and a platform admin. It never reads `.env` files. Use `npm --prefix apps/web run test:e2e:serve` to keep the stack running for manual inspection.

Lint and type checks: `npm run lint` and `npm run typecheck`.

CI runs all of the above, a coverage gate on the API, Docker image builds, dependency audits, and a credential scan of the git history.

## Deployment

- **Dashboard:** configure Vercel with `apps/web` as the project root and supply the public web environment variables.
- **API and voice worker:** [`render.yaml`](render.yaml) defines one Render service that runs the API and the voice worker together. It deploys only after CI passes (`autoDeployTrigger: checksPass`). The free plan sleeps when idle, so use a paid plan before taking real calls.
- **Authentication:** register the deployed frontend callback URL in Supabase and restrict API CORS origins to the intended frontend domains.
- **Voice:** configure LiveKit and Twilio SIP routing, set `PUBLIC_API_URL`, point the Twilio number's voice webhook at `<PUBLIC_API_URL>/api/v1/telephony/twilio/inbound`, and supply the speech and language provider keys.
- **Before going live:** run `python apps/api/scripts/preflight.py` with production configuration. It authenticates against the database, Supabase, Redis, Gemini, Groq, Deepgram, LiveKit, and Twilio with read-only requests, and confirms the Twilio number routes to this API.

Set `ENVIRONMENT=production` on the API and worker. Public frontend variables are compiled into the web build; changing them requires a rebuild.

### Operational utilities

| Script in `apps/api/scripts/` | Purpose |
| --- | --- |
| `ensure_voice_storage.py` | Check or create the private recording bucket |
| `preflight.py` | Verify every production credential and the schema with read-only requests |
| `seed_global_voice_prompts.py` | Render and upload the shared voice prompts |
| `seed_clinic_demo.py` | Populate a disposable clinic with fictional activity |

The demo seeder replaces records for the selected clinic and requires explicit clinic confirmation in a non-production environment. Review each utility's configuration before running it.

## Operational scope

Use synthetic patient data for development and evaluation. The application has not been validated for clinical decision making or handling real patient data. Live voice behavior requires separate verification with configured provider accounts; isolated tests do not establish carrier or provider reliability. `/health` reports process availability; `/health/ready` also checks the database and Redis.

## Contributing and security

See the [contribution guide](.github/CONTRIBUTING.md) for development guidelines and the [security policy](.github/SECURITY.md) for reporting vulnerabilities privately.

## License

[MIT](LICENSE). Third-party dependencies, media assets, and provider services are subject to their respective terms.
