import { expect, test } from '../../support/fixtures';

test("another clinic's doctor never sees this clinic's patients", async ({ page, desk }) => {
  const visit = await desk.walkIn(`Private ${Date.now()}`);

  await page.goto('/clinic/patients');
  await expect(page.getByRole('heading', { name: 'Patients' })).toBeVisible();
  await expect(page.getByText(visit.patient_name)).toHaveCount(0);

  await page.goto('/clinic/schedule');
  await page.getByRole('button', { name: /^All Patients/ }).click();
  await expect(page.getByText(visit.patient_name)).toHaveCount(0);
});

test("another clinic's token cannot read or change this clinic's visit", async ({ desk, otherClinicApi }) => {
  const visit = await desk.walkIn(`Guarded ${Date.now()}`);
  const attempts: [string, string, unknown?][] = [
    ['GET', `/api/v1/appointments/${visit.id}`],
    ['GET', `/api/v1/appointments/${visit.id}/payments`],
    ['PATCH', `/api/v1/appointments/${visit.id}/clinical`, { notes: 'tampered' }],
    ['POST', `/api/v1/appointments/${visit.id}/complete`],
    ['PATCH', `/api/v1/appointments/${visit.id}/collect-fee`, { amount_received: 1 }],
    ['POST', `/api/v1/appointments/${visit.id}/cancel`, { reason: 'tampered' }],
  ];
  for (const [method, path, body] of attempts) {
    const response = await otherClinicApi.call(method, path, body);
    expect([403, 404], `${method} ${path}`).toContain(response.status());
  }
  expect((await desk.visit(visit.id)).status).not.toBe('cancelled');
});
