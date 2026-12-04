import { expect, test } from '../../support/fixtures';

test('doctor calls a patient in, writes notes and completes the visit', async ({ page, desk, doctorApi }) => {
  const first = await desk.walkIn(`Consult ${Date.now()}`);
  const second = await desk.walkIn(`Next ${Date.now()}`);

  await page.goto('/clinic');
  const status = page.getByRole('region', { name: 'OPD status' });
  await status.getByRole('button', { name: 'Call In' }).click();

  await expect(page.getByRole('heading', { level: 2, name: first.patient_name })).toBeVisible();
  await page.getByPlaceholder(/Diagnosis or main symptoms/).fill('Viral fever');
  await page.getByPlaceholder(/Clinical observations/).fill('Paracetamol 500mg TDS for 3 days. Review if fever persists.');

  await page.getByRole('button', { name: 'End & Call Next' }).click();
  const confirm = page.getByRole('alertdialog', { name: 'Complete Consultation' });
  await expect(confirm).toBeVisible();
  await confirm.getByRole('button', { name: 'Complete & Call Next' }).click();

  await expect(page.getByText(`Consultation completed for ${first.patient_name}`)).toBeVisible();
  await expect(page.getByRole('heading', { level: 2, name: second.patient_name })).toBeVisible();

  const completed = await doctorApi.visit(first.id);
  expect(completed.status).toBe('completed');
  expect(completed.notes ?? '').toContain('Paracetamol 500mg');

  await page.reload();
  await expect(page.getByRole('heading', { level: 2, name: second.patient_name })).toBeVisible();
});

test('every doctor page opens without errors @smoke', async ({ page }) => {
  const pages: [string, RegExp][] = [
    ['/clinic', /Consultation Desk/],
    ['/clinic/schedule', /Clinic Schedule/],
    ['/clinic/patients', /Patients/],
    ['/clinic/revenue', /Revenue Desk/],
    ['/clinic/analytics', /./],
    ['/clinic/calls', /./],
    ['/clinic/settings', /./],
    ['/clinic/schedule/history', /Schedule changes/],
  ];
  for (const [path, heading] of pages) {
    await page.goto(path);
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(page.getByRole('heading', { level: 1, name: heading }).first()).toBeVisible();
  }
});

test('revenue desk reflects a paid visit', async ({ page, desk, doctorApi }) => {
  const visit = await desk.walkIn(`Paid ${Date.now()}`);
  await doctorApi.json('POST', `/api/v1/appointments/${visit.id}/complete`);
  await desk.json('PATCH', `/api/v1/appointments/${visit.id}/collect-fee`, {
    amount_received: 500,
    payment_method: 'UPI',
    reference: 'UPI-E2E-1',
    idempotency_key: `e2e-${visit.id}`,
  });

  await page.goto('/clinic/revenue');
  await expect(page.getByText(visit.patient_name)).toBeVisible();
  await expect(page.getByText(/₹\s?500(\.00)?/).first()).toBeVisible();
});
