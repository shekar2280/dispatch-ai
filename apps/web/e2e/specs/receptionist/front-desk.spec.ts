import { expect, test } from '../../support/fixtures';
import { parseTimeToHHmm } from '../../../src/lib/clinic-time';
import { clinicDate, personas, uniquePhone } from '../../support/environment';

test('receptionist books a patient for tomorrow from the schedule', async ({ page, desk }) => {
  const name = `Booked ${Date.now()}`;
  await page.goto('/clinic/schedule');
  await expect(page.getByRole('heading', { name: 'Clinic Schedule' })).toBeVisible();
  await page.getByRole('button', { name: 'Next day' }).click();

  const slots = page.getByRole('region', { name: 'Appointment time slots' });
  const firstSlot = slots.getByRole('button', { name: /Available/ }).first();
  const slotLabel = (await firstSlot.textContent())?.match(/\d{1,2}:\d{2}\s?[AP]M/)?.[0];
  await firstSlot.click();

  const dialog = page.getByRole('dialog', { name: 'Book appointment' });
  await dialog.getByLabel('Patient name').fill(name);
  await dialog.getByLabel('Contact number').fill(uniquePhone());
  await dialog.getByRole('button', { name: 'Book appointment' }).click();
  await expect(dialog).toBeHidden();

  const tomorrow = clinicDate(personas().receptionist.timezone!, 1);
  type Row = { patient_name: string; appointment_date?: string; appointment_time?: string };
  let visit: Row | undefined;
  await expect
    .poll(async () => {
      const rows = await desk.json<Row[]>('GET', `/api/v1/appointments?target_date=${tomorrow}`);
      visit = rows.find(row => row.patient_name === name);
      return Boolean(visit);
    }, { message: 'the booking must be stored for tomorrow' })
    .toBe(true);
  expect(slotLabel, 'the clicked slot shows its time').toBeTruthy();
  expect(visit!.appointment_date).toBe(tomorrow);
  expect(visit!.appointment_time).toBe(parseTimeToHHmm(slotLabel!));
});

test('walk-in patient appears in the waiting room', async ({ page, desk }) => {
  const visit = await desk.walkIn(`Walk-in ${Date.now()}`);
  await page.goto('/clinic/schedule');
  await page.getByRole('button', { name: /^Waiting Room/ }).click();
  await expect(page.getByRole('link', { name: visit.patient_name })).toBeVisible();
});

test('reception cannot open doctor-only pages', async ({ page }) => {
  for (const path of ['/clinic', '/clinic/patients', '/clinic/revenue', '/clinic/analytics', '/clinic/settings']) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/clinic\/schedule/);
  }
});

test('schedule survives a failing slots request without crashing', async ({ page }) => {
  await page.route('**/api/v1/appointments/slots**', route =>
    route.fulfill({ status: 503, contentType: 'text/html', headers: { 'x-e2e-fault': '1' }, body: '<h1>Upstream unavailable</h1>' }),
  );
  await page.goto('/clinic/schedule');
  await expect(page.getByRole('heading', { name: 'Clinic Schedule' })).toBeVisible();
  await expect(page.getByRole('button', { name: /^Waiting Room/ })).toBeVisible();
});
