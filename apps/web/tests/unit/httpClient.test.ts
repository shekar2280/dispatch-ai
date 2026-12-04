import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { ApiError, httpClient } from '@/lib/api/httpClient';
import { API, server } from './server';

vi.mock('@/lib/supabase/client', () => ({
  createClient: () => ({
    auth: {
      onAuthStateChange: vi.fn(),
      getSession: vi.fn().mockResolvedValue({
        data: { session: { access_token: 'session-token', expires_at: Math.floor(Date.now() / 1000) + 3600 } },
      }),
    },
  }),
}));

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (error) {
    return error as ApiError;
  }
  throw new Error('Expected the request to fail');
}

describe('httpClient', () => {
  it('sends the session token, org id and JSON body', async () => {
    let seen: { auth: string | null; org: string | null; type: string | null; body: unknown } | undefined;
    server.use(
      http.post(`${API}/api/v1/appointments/walkin`, async ({ request }) => {
        seen = {
          auth: request.headers.get('authorization'),
          org: request.headers.get('x-org-id'),
          type: request.headers.get('content-type'),
          body: await request.json(),
        };
        return HttpResponse.json({ id: 'visit-1' }, { status: 201 });
      }),
    );

    const result = await httpClient.post<{ id: string }>('/api/v1/appointments/walkin', { patient_name: 'Asha' }, { orgId: 'org-1' });

    expect(result).toEqual({ id: 'visit-1' });
    expect(seen).toEqual({
      auth: 'Bearer session-token',
      org: 'org-1',
      type: 'application/json',
      body: { patient_name: 'Asha' },
    });
  });

  it('drops empty query params and keeps falsy values that matter', async () => {
    let url = '';
    server.use(
      http.get(`${API}/api/v1/appointments/slots`, ({ request }) => {
        url = request.url;
        return HttpResponse.json([]);
      }),
    );

    await httpClient.get('/api/v1/appointments/slots', { params: { date: '2026-12-01', doctor_id: undefined, page: 0, open: false, q: null } });

    const params = new URL(url).searchParams;
    expect(params.get('date')).toBe('2026-12-01');
    expect(params.get('page')).toBe('0');
    expect(params.get('open')).toBe('false');
    expect(params.has('doctor_id')).toBe(false);
    expect(params.has('q')).toBe(false);
  });

  it('returns null for 204 and text for non-JSON bodies', async () => {
    server.use(
      http.delete(`${API}/api/v1/team/invites/1`, () => new HttpResponse(null, { status: 204 })),
      http.get(`${API}/health`, () => HttpResponse.text('ok')),
    );
    expect(await httpClient.delete('/api/v1/team/invites/1')).toBeNull();
    expect(await httpClient.get('/health')).toBe('ok');
  });

  it.each([
    ['a string detail', { detail: 'Slot already taken' }, 'Slot already taken'],
    ['one validation error', { detail: [{ msg: 'Field required' }] }, 'Field required'],
    ['several validation errors', { detail: [{ msg: 'Field required' }, { msg: 'Too long' }] }, 'Field required (and 1 more)'],
    ['an object detail', { detail: { error: 'pending_deletion' } }, 'Request rejected by the server.'],
    ['a message field', { message: 'Upstream timeout' }, 'Upstream timeout'],
  ])('turns %s into a readable ApiError', async (_label, payload, message) => {
    server.use(http.post(`${API}/api/v1/appointments/book`, () => HttpResponse.json(payload, { status: 409 })));

    const error = await failure(httpClient.post('/api/v1/appointments/book', {}));

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(409);
    expect(error.message).toBe(message);
    expect(error.data).toEqual(payload);
  });

  it('keeps the status when the server returns an HTML error page', async () => {
    server.use(http.get(`${API}/api/v1/appointments/queue`, () => HttpResponse.html('<h1>Bad gateway</h1>', { status: 502 })));

    const error = await failure(httpClient.get('/api/v1/appointments/queue'));

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(502);
  });
});
