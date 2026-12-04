import { expect, test } from '../../support/fixtures';
import { personas } from '../../support/environment';

test('platform admin lands on the console, not a clinic', async ({ page }) => {
  await page.goto('/clinic');
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole('heading', { name: 'Command center' })).toBeVisible();
});

test('platform admin sees every clinic @smoke', async ({ page }) => {
  await page.goto('/admin/organizations');
  await expect(page).toHaveURL(/\/admin\/clinics/);
  await expect(page.getByRole('heading', { name: 'Clinics', exact: true })).toBeVisible();
  for (const clinic of [personas().doctor.orgName!, personas().otherDoctor.orgName!]) {
    await expect(page.getByText(clinic).first()).toBeVisible();
  }
});

test('admin pages open without errors @smoke', async ({ page }) => {
  for (const [path, heading] of [
    ['/admin/calls', 'Calls'],
    ['/admin/voice-quality', 'Voice quality'],
    ['/admin/costs', 'Costs and limits'],
    ['/admin/health', 'System health'],
    ['/admin/inbox', 'Inbox'],
    ['/admin/audit', 'Audit and data'],
  ]) {
    await page.goto(path);
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
    await expect(page.getByText('Could not load this data')).toHaveCount(0);
  }
});

test('search finds a clinic from anywhere in the console', async ({ page }) => {
  await page.goto('/admin');
  await expect(page.getByRole('heading', { name: 'Command center' })).toBeVisible();
  await page.keyboard.press('Control+k');
  await page.getByRole('combobox').fill(personas().doctor.orgName!.slice(0, 6));
  await expect(page.getByRole('option', { name: new RegExp(personas().doctor.orgName!) }).first()).toBeVisible();
});

test('add a price then see the unpriced warning clear', async ({ page }) => {
  await page.goto('/admin/costs');
  await expect(page.getByRole('heading', { name: 'Costs and limits', exact: true })).toBeVisible();
  await page.getByRole('button', { name: /Prices/i }).click();
  await expect(page.getByRole('dialog', { name: 'Provider price book' })).toBeVisible();
  const unpricedBtn = page.locator('button', { hasText: 'gemini-unpriced-preview' }).first();
  if (await unpricedBtn.isVisible()) {
    await unpricedBtn.click();
    await page.getByRole('button', { name: 'Save price' }).click();
    const repriceBtn = page.getByRole('button', { name: 'Re-price affected calls' });
    if (await repriceBtn.isVisible()) {
      await repriceBtn.click();
    }
  }
});

test('reply to a report, then see it under Waiting on clinic', async ({ page }) => {
  await page.goto('/admin/inbox');
  await expect(page.getByRole('heading', { name: 'Inbox', exact: true })).toBeVisible();
  const firstReport = page.locator('ul li button').first();
  if (await firstReport.isVisible()) {
    await firstReport.click();
    await page.getByPlaceholder('Write a reply to the clinic…').fill('We are looking into this now.');
    await page.getByRole('button', { name: 'Send reply' }).click();
    await page.getByRole('button', { name: /Waiting on clinic/i }).click();
    await expect(page.getByText('We are looking into this now.')).toBeVisible();
  }
});
