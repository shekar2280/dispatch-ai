# Database

The schema lives in [`migrations/`](migrations). It is the only source of truth for the database. The API tests, the CI end-to-end stack and local development all build from it.

## Local development

```bash
npx supabase start      # Postgres, Auth and Studio in Docker
npx supabase db reset   # rebuild the database from migrations/
```

## Hosted Supabase project

Link the project and push the migrations:

```bash
npx supabase link --project-ref <project-ref>
npx supabase db push
```

To change the schema, add a new timestamped file to `migrations/`. Do not edit a migration that has already been applied.

## Tables

| Table | Purpose |
| :--- | :--- |
| `organizations` | Clinic profile, region, booking rules, billing catalog, services, intake form and voice settings |
| `clinic_hours` | Weekly opening hours; two rows on one weekday form a split shift |
| `clinic_exceptions` | Holidays, closures and one-off hours that replace the weekly hours |
| `users` | Clinic staff (doctor or receptionist) and platform admins, keyed to `auth.users` |
| `invitations` | Pending staff invites with hashed tokens |
| `subscriptions` | Plan, status and monthly voice-minute allowance |
| `patients` | Patient records; a phone number can be shared by a family |
| `appointments` | One row per visit: schedule, arrival, clinical notes, vitals, prescription and bill items |
| `calls` | Voice calls: caller, transcript, summary, outcome, recording and transfer |
| `appointment_events` | Audit trail of who (staff user or voice call) changed each appointment |
| `payments` | Payments and refunds collected against appointments |

Row level security is enabled on every table. The API connects with the service role. Signed-in browsers can only read their own clinic's `calls` and `appointments`, for realtime updates.
