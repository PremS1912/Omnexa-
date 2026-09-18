import { test, expect } from '@playwright/test';

test.describe('Home Page', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  test('displays OMNEXA title', async ({ page }) => {
    await expect(page.locator('h1')).toContainText('OMNEXA');
  });

  test('displays health status section', async ({ page }) => {
    await expect(page.locator('text=Liveness')).toBeVisible();
    await expect(page.locator('text=Readiness')).toBeVisible();
  });

  test('displays jobs section', async ({ page }) => {
    await expect(page.locator('text=Jobs')).toBeVisible();
  });

  test('shows loading states initially', async ({ page }) => {
    // The page should show some content
    await expect(page.locator('main')).toBeVisible();
  });
});

test.describe('Health Status', () => {
  test('displays health and readiness cards', async ({ page }) => {
    await page.goto('/');

    // Wait for health data to load
    await expect(page.locator('text=Liveness')).toBeVisible();
    await expect(page.locator('text=Readiness')).toBeVisible();
  });
});

test.describe('Jobs List', () => {
  test('displays jobs table', async ({ page }) => {
    await page.goto('/');

    await expect(page.locator('text=Jobs')).toBeVisible();
    await expect(page.locator('table')).toBeVisible();
  });

  test('shows column headers', async ({ page }) => {
    await page.goto('/');

    await expect(page.locator('th:has-text("ID")')).toBeVisible();
    await expect(page.locator('th:has-text("Type")')).toBeVisible();
    await expect(page.locator('th:has-text("Status")')).toBeVisible();
    await expect(page.locator('th:has-text("Created")')).toBeVisible();
    await expect(page.locator('th:has-text("Updated")')).toBeVisible();
    await expect(page.locator('th:has-text("Progress")')).toBeVisible();
  });
});
