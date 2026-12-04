import { defineConfig, devices } from '@playwright/test';

const desktop = devices['Desktop Chrome'];
const session = (role: string) => ({ ...desktop, storageState: `playwright/.auth/${role}.json` });

export default defineConfig({
  testDir: './e2e/specs',
  globalSetup: './e2e/support/seed.ts',
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI
    ? [['list'], ['html', { open: 'never' }], ['junit', { outputFile: 'test-results/e2e-junit.xml' }]]
    : [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: process.env.E2E_BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    reducedMotion: 'reduce',
  },
  projects: [
    { name: 'auth', testMatch: /auth\.setup\.ts/, use: desktop },
    { name: 'public', testMatch: /public\/.*\.spec\.ts/, use: desktop },
    { name: 'doctor', testMatch: /doctor\/.*\.spec\.ts/, dependencies: ['auth'], use: session('doctor') },
    {
      name: 'receptionist',
      testMatch: /receptionist\/.*\.spec\.ts/,
      dependencies: ['auth'],
      use: session('receptionist'),
    },
    { name: 'admin', testMatch: /admin\/.*\.spec\.ts/, dependencies: ['auth'], use: session('admin') },
    { name: 'security', testMatch: /security\/.*\.spec\.ts/, dependencies: ['auth'], use: session('otherDoctor') },
  ],
});
