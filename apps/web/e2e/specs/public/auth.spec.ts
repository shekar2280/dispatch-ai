import { expect, test } from '../../support/fixtures';
import { personas } from '../../support/environment';

test('landing page loads and leads to sign in @smoke', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveTitle(/.+/);
  await page.goto('/login');
  await expect(page.getByRole('heading', { name: 'Welcome back.' })).toBeVisible();
  await expect(page.getByRole('link', { name: /sign up|create/i }).first()).toBeVisible();
});

test('wrong password is refused with a clear message @smoke', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Email address').fill(personas().doctor.email);
  await page.getByLabel('Password', { exact: true }).fill('definitely-not-the-password');
  await page.getByRole('button', { name: /^Sign in$/ }).click();
  await expect(page.getByText(/invalid/i)).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

test('clinic pages require a signed-in user @smoke', async ({ page }) => {
  for (const path of ['/clinic', '/clinic/schedule', '/admin']) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/login/);
  }
});

test('sign-up page is reachable @smoke', async ({ page }) => {
  await page.goto('/signup');
  await expect(page.getByRole('heading').first()).toBeVisible();
  await expect(page.getByLabel(/email/i).first()).toBeVisible();
});
