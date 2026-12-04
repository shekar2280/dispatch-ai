-- >>> 20261130000000_initial_schema.sql


create table organizations (
  id                   uuid primary key default gen_random_uuid(),
  name                 text not null,
  phone                text,
  address              text,
  city                 text,
  country_code         char(2) not null,
  emergency_phone      text,
  timezone             text not null,
  currency_code        char(3) not null,
  inbound_voice_number text unique,
  voice_settings       jsonb not null default '{}',
  specialty            text,
  services_offered     jsonb not null default '[]',
  intake_schema        jsonb not null default '{"core": {"gender": "optional", "dob": "optional", "address": "optional", "blood_group": "optional"}, "custom": []}',

  slot_minutes         smallint not null default 30 check (slot_minutes > 0),
  patients_per_slot    smallint not null default 1  check (patients_per_slot > 0),
  buffer_minutes       smallint not null default 0  check (buffer_minutes >= 0),
  max_daily_patients   smallint check (max_daily_patients > 0),
  weekly_hours         jsonb not null default '{}' constraint organizations_weekly_hours_object check (jsonb_typeof(weekly_hours) = 'object'),

  consultation_fee     numeric(12, 2) not null default 0 check (consultation_fee >= 0),
  billing_catalog      jsonb not null default '[]',

  deleted_at           timestamptz,
  purge_after          timestamptz,

  created_at           timestamptz not null default now()
);
create index idx_organizations_purge_after on organizations(purge_after) where purge_after is not null;

create table clinic_exceptions (
  id        uuid primary key default gen_random_uuid(),
  org_id    uuid not null references organizations(id) on delete cascade,
  starts_on date not null,
  ends_on   date not null check (ends_on >= starts_on),
  is_closed boolean not null,
  opens_at  time,
  closes_at time,
  note      text,
  check (is_closed = (opens_at is null)),
  check (opens_at is null or closes_at > opens_at)
);
create index idx_clinic_exceptions_org on clinic_exceptions(org_id, starts_on, ends_on);

create type user_role as enum ('doctor', 'receptionist');

create table users (
  id                uuid primary key references auth.users(id) on delete cascade,
  org_id            uuid references organizations(id) on delete cascade,
  email             text not null unique,
  full_name         text not null,
  role              user_role,
  is_active         boolean not null default true,
  is_platform_admin boolean not null default false,
  deleted_at        timestamptz,
  created_at        timestamptz not null default now(),
  check (is_platform_admin or (org_id is not null and role is not null))
);
create index idx_users_org on users(org_id);

create table invitations (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references organizations(id) on delete cascade,
  email      text not null,
  role       user_role not null,
  token_hash text not null unique,
  invited_by uuid not null references users(id) on delete cascade,
  expires_at timestamptz not null,
  unique (org_id, email)
);

create table subscriptions (
  org_id             uuid primary key references organizations(id) on delete cascade,
  plan               text not null default 'free' check (plan in ('free', 'starter', 'pro')),
  status             text not null default 'active' check (status in ('trialing', 'active', 'past_due', 'cancelled')),
  voice_minutes      integer not null default 60 check (voice_minutes >= 0),
  voice_seconds_used integer not null default 0 check (voice_seconds_used >= 0),
  period_ends_at     timestamptz not null
);

create table patients (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references organizations(id) on delete cascade,
  phone      text not null,
  full_name  text not null,
  dob        date,
  gender     text,
  notes      text,
  created_at timestamptz not null default now(),
  unique (org_id, id)
);
create index idx_patients_phone on patients(org_id, phone);

create type appointment_status as enum ('booked', 'arrived', 'completed', 'cancelled', 'no_show');

create table appointments (
  id                  uuid primary key default gen_random_uuid(),
  org_id              uuid not null references organizations(id) on delete cascade,
  patient_id          uuid not null,
  doctor_id           uuid references users(id) on delete set null,
  source              text not null check (source in ('voice', 'walk_in', 'staff')),
  status              appointment_status not null default 'booked',
  scheduled_at        timestamptz not null,
  arrived_at          timestamptz,
  chief_complaint     text,
  notes               text,
  vitals              jsonb,
  prescription        jsonb,
  bill_items          jsonb not null default '[]',
  custom_fields       jsonb not null default '{}',
  billed_on           date,
  billed_at           timestamptz,
  cancellation_reason text,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  foreign key (org_id, patient_id) references patients(org_id, id) on delete cascade
);
create index idx_appointments_day on appointments(org_id, scheduled_at);
create index idx_appointments_patient on appointments(patient_id, scheduled_at desc);
create index idx_appointments_billed_on on appointments(org_id, billed_on) where billed_on is not null;

create table calls (
  id                     uuid primary key default gen_random_uuid(),
  org_id                 uuid not null references organizations(id) on delete cascade,
  caller_phone           text not null,
  patient_id             uuid references patients(id) on delete set null,
  appointment_id         uuid references appointments(id) on delete set null,
  started_at             timestamptz not null default now(),
  ended_at               timestamptz,
  duration_seconds       integer check (duration_seconds >= 0),
  reserved_seconds       integer check (reserved_seconds >= 0),
  billed_seconds         integer check (billed_seconds >= 0),
  transcript             jsonb not null default '[]',
  summary                text,
  recording_path         text,
  audio_purged_at        timestamptz,
  outcome                text,
  end_reason             text,
  telemetry              jsonb,
  transferred_to_user_id uuid references users(id) on delete set null,
  transferred_at         timestamptz,
  twilio_call_sid        text,
  twilio_child_sid       text,
  language               text,
  cost_status            text not null default 'pending' check (cost_status in ('pending','partial','final','not_applicable'))
);
create index idx_calls_org_time on calls(org_id, started_at desc);
create index idx_calls_started_at on calls(started_at desc);
create index idx_calls_open_by_org on calls(org_id) where ended_at is null;
create index idx_calls_twilio_call_sid on calls(twilio_call_sid);

create table appointment_events (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null references organizations(id) on delete cascade,
  appointment_id  uuid not null references appointments(id) on delete cascade,
  event_type      text not null check (event_type in (
    'booked', 'rescheduled', 'arrived', 'completed', 'cancelled', 'no_show', 'requeued'
  )),
  actor_user_id   uuid references users(id) on delete set null,
  actor_call_id   uuid references calls(id) on delete set null,
  reason          text,
  metadata        jsonb not null default '{}',
  created_at      timestamptz not null default now(),
  check (actor_user_id is not null or actor_call_id is not null)
);
create index idx_appointment_events_appt on appointment_events(appointment_id, created_at desc);
create index idx_appointment_events_org_time on appointment_events(org_id, created_at desc);

create type payment_status as enum ('paid', 'pending', 'refunded');

create table payments (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references organizations(id) on delete cascade,
  appointment_id uuid not null references appointments(id) on delete cascade,
  amount         numeric(12, 2) not null,
  status         payment_status not null,
  method         varchar not null,
  reference      varchar,
  idempotency_key text,
  received_by    uuid references users(id) on delete set null,
  received_at    timestamptz not null default now(),
  unique (appointment_id, idempotency_key)
);
create index idx_payments_org_date on payments(org_id, received_at desc);
create index idx_payments_appointment on payments(appointment_id);

create table admin_actions (
  id            uuid primary key default gen_random_uuid(),
  actor_user_id uuid references users(id) on delete set null,
  actor_email   text not null,
  action        text not null,
  target_type   text not null,
  target_id     text,
  org_id        uuid references organizations(id) on delete set null,
  reason        text not null,
  before        jsonb not null default '{}',
  after         jsonb not null default '{}',
  created_at    timestamptz not null default now()
);
create index idx_admin_actions_time on admin_actions(created_at desc);
create index idx_admin_actions_org on admin_actions(org_id, created_at desc);

create table feedback (
  id               uuid primary key default gen_random_uuid(),
  org_id           uuid references organizations(id) on delete cascade,
  user_id          uuid references users(id) on delete set null,
  category         text not null check (category in ('feedback', 'review', 'bug', 'feature', 'help')),
  rating           smallint check (rating between 1 and 5),
  subject          text,
  message          text not null,
  page             text,
  status           text not null default 'new' check (status in ('new', 'open', 'waiting_on_clinic', 'resolved')),
  priority         text not null default 'normal' check (priority in ('low', 'normal', 'high', 'urgent')),
  assignee_id      uuid references users(id) on delete set null,
  call_id          uuid references calls(id) on delete set null,
  context          jsonb not null default '{}'::jsonb,
  last_activity_at timestamptz not null default now(),
  awaiting         text not null default 'admin' check (awaiting in ('admin', 'clinic', 'none')),
  clinic_unread    boolean not null default false,
  resolved_at      timestamptz,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);
create index idx_feedback_status_time on feedback(status, created_at desc);
create index idx_feedback_org on feedback(org_id, created_at desc);

create table feedback_messages (
  id             uuid primary key default gen_random_uuid(),
  feedback_id    uuid not null references feedback(id) on delete cascade,
  author_user_id uuid references users(id) on delete set null,
  author_kind    text not null check (author_kind in ('admin', 'clinic', 'system')),
  body           text not null check (length(body) between 1 and 4000),
  internal       boolean not null default false,
  created_at     timestamptz not null default now()
);
create index idx_feedback_messages_thread on feedback_messages(feedback_id, created_at);

create table provider_prices (
  id                 uuid primary key default gen_random_uuid(),
  provider           text not null,
  sku                text not null,
  unit               text not null check (unit in ('input_token','cached_input_token','output_token','thinking_token','audio_second','character','minute')),
  unit_price_usd     numeric(18,10) not null check (unit_price_usd >= 0),
  included_per_month numeric(18,2) not null default 0,
  tier               text not null default 'paid' check (tier in ('free','paid')),
  effective_from     timestamptz not null,
  effective_to       timestamptz,
  source_url         text,
  note               text,
  created_by         uuid references users(id) on delete set null,
  created_at         timestamptz not null default now()
);
create index idx_provider_prices_lookup on provider_prices(provider, sku, unit, effective_from desc);

create table usage_costs (
  id             uuid primary key default gen_random_uuid(),
  call_id        uuid references calls(id) on delete set null,
  org_id         uuid references organizations(id) on delete set null,
  occurred_at    timestamptz not null,
  provider       text not null,
  component      text not null check (component in ('telephony','sip','stt','tts','llm','agent','other')),
  sku            text not null,
  unit           text not null,
  quantity       numeric(18,4) not null,
  unit_price_usd numeric(18,10),
  amount         numeric(14,6),
  currency       text,
  amount_usd     numeric(14,6),
  source         text not null check (source in ('provider_reported','metered','unpriced')),
  status         text not null default 'pending' check (status in ('pending','final','unavailable')),
  provider_ref   text not null,
  price_id       uuid references provider_prices(id) on delete set null,
  attempts       int not null default 0,
  raw            jsonb,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  unique (provider, component, provider_ref)
);
create index idx_usage_costs_occurred on usage_costs(occurred_at desc);
create index idx_usage_costs_call on usage_costs(call_id);
create index idx_usage_costs_pending on usage_costs(status) where status = 'pending';

create table provider_statements (
  id           uuid primary key default gen_random_uuid(),
  provider     text not null,
  period_month date not null,
  amount       numeric(14,4) not null,
  currency     text not null,
  amount_usd   numeric(14,4) not null,
  source       text not null check (source in ('api','manual')),
  note         text,
  created_by   uuid references users(id) on delete set null,
  created_at   timestamptz not null default now(),
  unique (provider, period_month, source)
);

do $$
declare t text;
begin
  foreach t in array array[
    'organizations', 'clinic_exceptions', 'users', 'invitations',
    'subscriptions', 'patients', 'appointments', 'appointment_events', 'payments', 'calls',
    'admin_actions', 'feedback', 'feedback_messages', 'provider_prices', 'usage_costs', 'provider_statements'
  ] loop
    execute format('alter table %I enable row level security', t);
    execute format('create policy service_all on %I for all to service_role using (true) with check (true)', t);
  end loop;
end $$;

create policy clinic_reads_calls on calls for select to authenticated
  using (org_id = (select org_id from users where id = (select auth.uid())));
create policy clinic_reads_appointments on appointments for select to authenticated
  using (org_id = (select org_id from users where id = (select auth.uid())));
create policy clinic_reads_appointment_events on appointment_events for select to authenticated
  using (org_id = (select org_id from users where id = (select auth.uid())));

alter publication supabase_realtime add table calls, appointments;


-- >>> 20261202000000_weekly_hours_on_organizations.sql
alter table organizations
  add column if not exists weekly_hours jsonb not null default '{}';

do $$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'organizations_weekly_hours_object'
  ) then
    alter table organizations
      add constraint organizations_weekly_hours_object check (jsonb_typeof(weekly_hours) = 'object');
  end if;

  if to_regclass('public.clinic_hours') is not null then
    update organizations o
    set weekly_hours = coalesce((
      select jsonb_object_agg(day.weekday::text, day.windows)
      from (
        select h.weekday,
               jsonb_agg(jsonb_build_array(to_char(h.opens_at, 'HH24:MI'), to_char(h.closes_at, 'HH24:MI'))
                         order by h.opens_at) as windows
        from clinic_hours h
        where h.org_id = o.id
        group by h.weekday
      ) day
    ), '{}'::jsonb)
    where o.weekly_hours = '{}'::jsonb;

    drop table clinic_hours;
  end if;
end $$;

alter table appointment_events drop constraint if exists appointment_events_event_type_check;
alter table appointment_events add constraint appointment_events_event_type_check check (event_type in (
  'booked', 'rescheduled', 'arrived', 'completed', 'cancelled', 'no_show', 'requeued'
));


-- >>> 20261203000000_voice_call_reservations.sql
alter table calls
  add column if not exists reserved_seconds integer check (reserved_seconds >= 0),
  add column if not exists billed_seconds integer check (billed_seconds >= 0);

update calls
set billed_seconds = coalesce(duration_seconds, 0)
where ended_at is not null and billed_seconds is null;

create index if not exists idx_calls_open_by_org on calls(org_id) where ended_at is null;


-- >>> 20261204000000_gender_optional_intake.sql
alter table organizations
  alter column intake_schema set default '{"core": {"gender": "optional", "dob": "optional", "address": "optional", "blood_group": "optional"}, "custom": []}';

update organizations
set intake_schema = jsonb_set(intake_schema, '{core,gender}', '"optional"')
where intake_schema #>> '{core,gender}' = 'required';


-- >>> 20261205000000_admin_console.sql
alter table calls
  add column if not exists telemetry jsonb,
  add column if not exists end_reason text;

create index if not exists idx_calls_started_at on calls(started_at desc);

create table if not exists admin_actions (
  id            uuid primary key default gen_random_uuid(),
  actor_user_id uuid references users(id) on delete set null,
  actor_email   text not null,
  action        text not null,
  target_type   text not null,
  target_id     text,
  org_id        uuid references organizations(id) on delete set null,
  reason        text not null,
  before        jsonb not null default '{}',
  after         jsonb not null default '{}',
  created_at    timestamptz not null default now()
);
create index if not exists idx_admin_actions_time on admin_actions(created_at desc);
create index if not exists idx_admin_actions_org on admin_actions(org_id, created_at desc);

create table if not exists feedback (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid references organizations(id) on delete cascade,
  user_id     uuid references users(id) on delete set null,
  category    text not null check (category in ('feedback', 'review', 'bug', 'feature', 'help')),
  rating      smallint check (rating between 1 and 5),
  subject     text,
  message     text not null,
  page        text,
  status      text not null default 'new' check (status in ('new', 'triaged', 'done')),
  admin_note  text,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index if not exists idx_feedback_status_time on feedback(status, created_at desc);
create index if not exists idx_feedback_org on feedback(org_id, created_at desc);

alter table admin_actions enable row level security;
alter table feedback enable row level security;

do $$
begin
  if not exists (select 1 from pg_policies where tablename = 'admin_actions' and policyname = 'service_all') then
    create policy service_all on admin_actions for all to service_role using (true) with check (true);
  end if;
  if not exists (select 1 from pg_policies where tablename = 'feedback' and policyname = 'service_all') then
    create policy service_all on feedback for all to service_role using (true) with check (true);
  end if;
end $$;


-- >>> 20261210000000_real_costs_and_inbox.sql
alter table calls add column if not exists twilio_call_sid text;
alter table calls add column if not exists twilio_child_sid text;
alter table calls add column if not exists language text;
alter table calls add column if not exists cost_status text not null default 'pending'
  check (cost_status in ('pending','partial','final','not_applicable'));
create index if not exists idx_calls_twilio_call_sid on calls (twilio_call_sid);

create table if not exists provider_prices (
  id uuid primary key default gen_random_uuid(),
  provider text not null,
  sku text not null,
  unit text not null check (unit in ('input_token','cached_input_token','output_token','thinking_token','audio_second','character','minute')),
  unit_price_usd numeric(18,10) not null check (unit_price_usd >= 0),
  included_per_month numeric(18,2) not null default 0,
  tier text not null default 'paid' check (tier in ('free','paid')),
  effective_from timestamptz not null,
  effective_to timestamptz,
  source_url text,
  note text,
  created_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now()
);
create index if not exists idx_provider_prices_lookup on provider_prices (provider, sku, unit, effective_from desc);

create table if not exists usage_costs (
  id uuid primary key default gen_random_uuid(),
  call_id uuid references calls(id) on delete set null,
  org_id uuid references organizations(id) on delete set null,
  occurred_at timestamptz not null,
  provider text not null,
  component text not null check (component in ('telephony','sip','stt','tts','llm','agent','other')),
  sku text not null,
  unit text not null,
  quantity numeric(18,4) not null,
  unit_price_usd numeric(18,10),
  amount numeric(14,6),
  currency text,
  amount_usd numeric(14,6),
  source text not null check (source in ('provider_reported','metered','unpriced')),
  status text not null default 'pending' check (status in ('pending','final','unavailable')),
  provider_ref text not null,
  price_id uuid references provider_prices(id) on delete set null,
  attempts int not null default 0,
  raw jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (provider, component, provider_ref)
);
create index if not exists idx_usage_costs_occurred on usage_costs (occurred_at desc);
create index if not exists idx_usage_costs_call on usage_costs (call_id);
create index if not exists idx_usage_costs_pending on usage_costs (status) where status = 'pending';

create table if not exists provider_statements (
  id uuid primary key default gen_random_uuid(),
  provider text not null,
  period_month date not null,
  amount numeric(14,4) not null,
  currency text not null,
  amount_usd numeric(14,4) not null,
  source text not null check (source in ('api','manual')),
  note text,
  created_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now(),
  unique (provider, period_month, source)
);

alter table feedback add column if not exists priority text not null default 'normal' check (priority in ('low','normal','high','urgent'));
alter table feedback add column if not exists assignee_id uuid references users(id) on delete set null;
alter table feedback add column if not exists call_id uuid references calls(id) on delete set null;
alter table feedback add column if not exists context jsonb not null default '{}'::jsonb;
alter table feedback add column if not exists last_activity_at timestamptz not null default now();
alter table feedback add column if not exists awaiting text not null default 'admin' check (awaiting in ('admin','clinic','none'));
alter table feedback add column if not exists clinic_unread boolean not null default false;
alter table feedback add column if not exists resolved_at timestamptz;
alter table feedback drop constraint if exists feedback_status_check;
update feedback set status = case status when 'triaged' then 'open' when 'done' then 'resolved' else status end;
alter table feedback add constraint feedback_status_check check (status in ('new','open','waiting_on_clinic','resolved'));

create table if not exists feedback_messages (
  id uuid primary key default gen_random_uuid(),
  feedback_id uuid not null references feedback(id) on delete cascade,
  author_user_id uuid references users(id) on delete set null,
  author_kind text not null check (author_kind in ('admin','clinic','system')),
  body text not null check (length(body) between 1 and 4000),
  internal boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists idx_feedback_messages_thread on feedback_messages (feedback_id, created_at);

do $$
begin
  if exists (
    select 1 from information_schema.columns
    where table_schema = 'public' and table_name = 'feedback' and column_name = 'admin_note'
  ) then
    insert into feedback_messages (feedback_id, author_user_id, author_kind, body, internal, created_at)
    select id, null, 'admin', left(admin_note, 4000), true, updated_at
    from feedback
    where admin_note is not null and btrim(admin_note) <> '';
    alter table feedback drop column admin_note;
  end if;
end $$;

do $$
declare t text;
begin
  foreach t in array array['provider_prices', 'usage_costs', 'provider_statements', 'feedback_messages'] loop
    execute format('alter table %I enable row level security', t);
    if not exists (select 1 from pg_policies where tablename = t and policyname = 'service_all') then
      execute format('create policy service_all on %I for all to service_role using (true) with check (true)', t);
    end if;
  end loop;
end $$;


-- >>> 20261211000000_called_in_and_booking_guards.sql
alter table appointments add column if not exists called_in_at timestamptz;

alter table invitations add column if not exists full_name text;

alter table appointment_events drop constraint if exists appointment_events_event_type_check;
alter table appointment_events add constraint appointment_events_event_type_check check (event_type in (
  'booked', 'rescheduled', 'arrived', 'completed', 'cancelled', 'no_show', 'requeued', 'called_in'
));

create unique index if not exists uq_appointments_patient_active_slot
  on appointments (org_id, patient_id, scheduled_at)
  where status in ('booked', 'arrived');

create index if not exists ix_appointments_called_in
  on appointments (org_id)
  where called_in_at is not null;

