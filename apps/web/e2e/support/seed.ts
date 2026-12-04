import { createClient } from '@supabase/supabase-js';
import { mkdirSync, writeFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
import { PERSONAS_FILE, type Persona, type Personas, stackEnv } from './environment';

const PASSWORD = `E2e-${randomUUID()}`;
const ALL_DAY = Array.from({ length: 7 }, (_, weekday) => ({ weekday, opens_at: '00:00:00', closes_at: '23:59:00' }));

async function api<T>(path: string, token: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(`${stackEnv().apiUrl}${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  if (!response.ok) throw new Error(`Seeding failed: ${method} ${path} -> ${response.status} ${text}`);
  return (text ? JSON.parse(text) : null) as T;
}

async function signUp(label: string, fullName: string): Promise<Persona> {
  const env = stackEnv();
  const admin = createClient(env.supabaseUrl, env.serviceRoleKey, { auth: { persistSession: false } });
  const email = `${label}-${randomUUID().slice(0, 8)}@example.com`;
  const created = await admin.auth.admin.createUser({
    email,
    password: PASSWORD,
    email_confirm: true,
    user_metadata: { full_name: fullName },
  });
  if (created.error) throw created.error;
  const browser = createClient(env.supabaseUrl, env.anonKey, { auth: { persistSession: false } });
  const session = await browser.auth.signInWithPassword({ email, password: PASSWORD });
  if (session.error) throw session.error;
  return { id: created.data.user.id, email, password: PASSWORD, fullName, token: session.data.session.access_token };
}

async function openClinic(label: string, name: string, doctorName: string) {
  const doctor = await signUp(`${label}-doctor`, doctorName);
  await api('/api/v1/auth/onboard', doctor.token, 'POST', {
    name,
    full_name: doctorName,
    country_code: 'IN',
    timezone: 'Asia/Kolkata',
    currency_code: 'INR',
    consultation_fee: 500,
    slot_minutes: 15,
    primary_language: 'en',
  });
  await api('/api/v1/org/me/hours', doctor.token, 'PUT', { hours: ALL_DAY });
  const org = await api<{ id: string; name: string; timezone: string }>('/api/v1/org/me', doctor.token);
  return { doctor, org };
}

export default async function seed() {
  const env = stackEnv();
  const sunrise = await openClinic('sunrise', `Sunrise Clinic ${randomUUID().slice(0, 4)}`, 'Dr Meera Rao');
  const lakeside = await openClinic('lakeside', `Lakeside Clinic ${randomUUID().slice(0, 4)}`, 'Dr Arjun Nair');

  const receptionist = await signUp('sunrise-desk', 'Kavya Desk');
  const invite = await api<{ token: string }>('/api/v1/team/invites', sunrise.doctor.token, 'POST', {
    email: receptionist.email,
    role: 'receptionist',
  });
  await api('/api/v1/team/invites/accept', receptionist.token, 'POST', { token: invite.token });

  const platformAdmin = await signUp('platform-admin', 'Platform Admin');
  const service = createClient(env.supabaseUrl, env.serviceRoleKey, { auth: { persistSession: false } });
  const promoted = await service.from('users').insert({
    id: platformAdmin.id,
    email: platformAdmin.email,
    full_name: platformAdmin.fullName,
    is_platform_admin: true,
  });
  if (promoted.error) throw promoted.error;

  const personas: Personas = {
    doctor: { ...sunrise.doctor, orgId: sunrise.org.id, orgName: sunrise.org.name, timezone: sunrise.org.timezone },
    receptionist: { ...receptionist, orgId: sunrise.org.id, orgName: sunrise.org.name, timezone: sunrise.org.timezone },
    otherDoctor: { ...lakeside.doctor, orgId: lakeside.org.id, orgName: lakeside.org.name, timezone: lakeside.org.timezone },
    admin: { ...platformAdmin, orgId: null, orgName: null, timezone: null },
  };
  mkdirSync('playwright/.auth', { recursive: true });
  writeFileSync(PERSONAS_FILE, JSON.stringify(personas, null, 2));
}
