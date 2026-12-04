import { expect, test as setup } from '@playwright/test';
import { personas, type Role } from '../support/environment';

const destinations: Record<Role, RegExp> = {
  doctor: /\/clinic(\/|$|\?)/,
  receptionist: /\/clinic(\/|$|\?)/,
  otherDoctor: /\/clinic(\/|$|\?)/,
  admin: /\/admin(\/|$|\?)/,
};

for (const role of Object.keys(destinations) as Role[]) {
  setup(`sign in as ${role}`, async ({ page }) => {
    const persona = personas()[role];
    await page.goto('/login');
    await page.getByLabel('Email address').fill(persona.email);
    await page.getByLabel('Password', { exact: true }).fill(persona.password);
    await page.getByRole('button', { name: /^Sign in$/ }).click();
    await expect(page).toHaveURL(destinations[role], { timeout: 30_000 });
    await page.context().storageState({ path: `playwright/.auth/${role}.json` });
  });
}
