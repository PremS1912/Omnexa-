import { test, expect } from '@playwright/test';

// Unauthenticated visitors are redirected from protected routes to /login;
// the API is not required for these shell checks.
test.describe('App shell routing', () => {
  for (const route of ['/', '/agents', '/files', '/memory', '/chat', '/settings']) {
    test(`protected route ${route} redirects to login`, async ({ page }) => {
      await page.goto(route);
      await expect(page).toHaveURL(/\/login/);
      await expect(page.locator('h1')).toContainText('OMNEXA');
      await expect(page.getByRole('heading', { name: /sign in to omnexa/i })).toBeVisible();
    });
  }

  test('login page shows the auth form', async ({ page }) => {
    await page.goto('/login');
    await expect(page.getByLabel(/email address/i)).toBeVisible();
    await expect(page.getByLabel(/password/i)).toBeVisible();
    await expect(page.getByRole('button', { name: /sign in/i })).toBeVisible();
  });

  test('PWA manifest and offline page are served', async ({ page }) => {
    const manifest = await page.goto('/manifest.webmanifest');
    expect(manifest?.status()).toBe(200);
    await page.goto('/offline.html');
    await expect(page.locator('text=You are offline')).toBeVisible();
  });
});
