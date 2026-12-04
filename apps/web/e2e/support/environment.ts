import { readFileSync } from 'node:fs';

export const PERSONAS_FILE = 'playwright/.auth/personas.json';

export interface Persona {
  id: string;
  email: string;
  password: string;
  fullName: string;
  token: string;
  orgId?: string | null;
  orgName?: string | null;
  timezone?: string | null;
}

export type Role = 'doctor' | 'receptionist' | 'otherDoctor' | 'admin';
export type Personas = Record<Role, Persona>;

function required(name: string): string {
  const value = process.env[name]?.trim();
  if (!value) throw new Error(`${name} is not set. Run the suite with: npm run test:e2e`);
  return value;
}

export function stackEnv() {
  return {
    apiUrl: required('E2E_API_URL').replace(/\/$/, ''),
    baseUrl: required('E2E_BASE_URL').replace(/\/$/, ''),
    supabaseUrl: required('E2E_SUPABASE_URL'),
    anonKey: required('E2E_SUPABASE_ANON_KEY'),
    serviceRoleKey: required('E2E_SUPABASE_SERVICE_ROLE_KEY'),
  };
}

export function personas(): Personas {
  return JSON.parse(readFileSync(PERSONAS_FILE, 'utf8')) as Personas;
}

export function clinicDate(timezone: string, offsetDays = 0): string {
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: timezone }).format(new Date());
  const date = new Date(`${today}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + offsetDays);
  return date.toISOString().slice(0, 10);
}

export function uniquePhone(): string {
  return `+9198${String(Math.floor(Math.random() * 1e8)).padStart(8, '0')}`;
}
