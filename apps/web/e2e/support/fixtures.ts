import { test as base, expect, type APIRequestContext } from '@playwright/test';
import { personas, stackEnv, uniquePhone, type Persona } from './environment';

export interface Visit {
  id: string;
  patient_id: string;
  patient_name: string;
  status: string;
  notes?: string | null;
  total_fee?: number;
  balance_due?: number;
}

export class ClinicApi {
  constructor(
    private request: APIRequestContext,
    public persona: Persona,
  ) {}

  private headers() {
    return { Authorization: `Bearer ${this.persona.token}` };
  }

  async call(method: string, path: string, data?: unknown) {
    return this.request.fetch(`${stackEnv().apiUrl}${path}`, { method, data, headers: this.headers() });
  }

  async json<T>(method: string, path: string, data?: unknown): Promise<T> {
    const response = await this.call(method, path, data);
    expect(response.status(), `${method} ${path}: ${await response.text()}`).toBeLessThan(400);
    return (await response.json()) as T;
  }

  async walkIn(name: string, doctorId = personas().doctor.id): Promise<Visit> {
    return this.json<Visit>('POST', '/api/v1/appointments/walkin', {
      patient_name: name,
      patient_phone: uniquePhone(),
      doctor_id: doctorId,
    });
  }

  async visit(id: string): Promise<Visit> {
    return this.json<Visit>('GET', `/api/v1/appointments/${id}`);
  }
}

type Fixtures = { runtimeGuard: void; desk: ClinicApi; doctorApi: ClinicApi; otherClinicApi: ClinicApi };

export const test = base.extend<Fixtures>({
  runtimeGuard: [
    async ({ page }, provide) => {
      const problems: string[] = [];
      page.on('pageerror', error => problems.push(`Uncaught browser error: ${error.message}`));
      page.on('response', response => {
        if (response.status() >= 500 && response.url().includes('/api/v1/') && !response.headers()['x-e2e-fault']) {
          problems.push(`${response.status()} from ${response.request().method()} ${response.url()}`);
        }
      });
      await provide();
      expect(problems, 'The page must not crash or receive server errors').toEqual([]);
    },
    { auto: true },
  ],
  desk: async ({ request }, provide) => provide(new ClinicApi(request, personas().receptionist)),
  doctorApi: async ({ request }, provide) => provide(new ClinicApi(request, personas().doctor)),
  otherClinicApi: async ({ request }, provide) => provide(new ClinicApi(request, personas().otherDoctor)),
});

export { expect };
