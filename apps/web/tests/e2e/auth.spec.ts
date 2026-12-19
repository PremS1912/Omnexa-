import { test, expect } from '@playwright/test';

/**
 * Register -> dashboard -> login -> dashboard, through the real UI
 * against a real API.
 *
 * Prerequisites (the web server is started by playwright.config.ts):
 *   - API on http://localhost:8000 (NEXT_PUBLIC_API_URL overrides the
 *     Next rewrite target), backed by a migrated PostgreSQL.
 *   - A Playwright browser: `npx playwright install --only-shell chromium`
 *
 * Run: `npx playwright test tests/e2e/auth.spec.ts --project=chromium`
 * If the API is unreachable the test skips with the reason rather than
 * passing against a mock.
 */

const API_URL =
  process.env.NEXT_PUBLIC_API_URL && process.env.NEXT_PUBLIC_API_URL.trim().length > 0
    ? process.env.NEXT_PUBLIC_API_URL
    : 'http://localhost:8000';

test.describe('Auth journey', () => {
  test('register, reach dashboard, login again', async ({ page, request }) => {
    const health = await request.get(`${API_URL}/healthz`, { timeout: 5_000 }).catch(() => null);
    test.skip(
      !health?.ok(),
      `API not reachable at ${API_URL}; start it before running browser e2e`
    );

    const email = `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
    const password = 'password123';

    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Sign in to Omnexa' })).toBeVisible();

    // Register.
    await page.getByRole('button', { name: 'Sign up' }).click();
    await expect(page.getByRole('heading', { name: 'Create an account' })).toBeVisible();
    await page.getByLabel('Email address').fill(email);
    await page.getByLabel('Password').fill(password);
    await page.getByRole('button', { name: 'Create Account' }).click();

    // Dashboard: authenticated shell with Jobs + Agent runs.
    await expect(page.getByRole('heading', { name: 'Jobs' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Agent runs' })).toBeVisible();
    await expect(page.getByText(email)).toBeVisible();

    // Logout via the button (revokes the refresh cookie).
    await page.getByRole('button', { name: 'Logout' }).click();
    await expect(page.getByRole('heading', { name: 'Sign in to Omnexa' })).toBeVisible();

    // Login with the same credentials reaches the dashboard again.
    await page.getByLabel('Email address').fill(email);
    await page.getByLabel('Password').fill(password);
    await page.getByRole('button', { name: 'Sign In' }).click();
    await expect(page.getByRole('heading', { name: 'Jobs' })).toBeVisible();
    await expect(page.getByText(email)).toBeVisible();
  });

  test('logout button returns to sign-in', async ({ page, request }) => {
    const health = await request.get(`${API_URL}/healthz`, { timeout: 5_000 }).catch(() => null);
    test.skip(!health?.ok(), `API not reachable at ${API_URL}`);

    const email = `e2e-logout-${Date.now()}@example.com`;
    await page.goto('/');
    await page.getByRole('button', { name: 'Sign up' }).click();
    await page.getByLabel('Email address').fill(email);
    await page.getByLabel('Password').fill('password123');
    await page.getByRole('button', { name: 'Create Account' }).click();
    await expect(page.getByRole('heading', { name: 'Jobs' })).toBeVisible();

    await page.getByRole('button', { name: 'Logout' }).click();
    await expect(page.getByRole('heading', { name: 'Sign in to Omnexa' })).toBeVisible();
  });
});
