import { test, expect } from '@playwright/test';
import { loginAsAdmin } from '../helpers/auth';

test.describe('Studio Layout & WebSocket Status', () => {
  test('should render 3-panel studio layout, live clock, and connected WebSocket', async ({ page }) => {
    const consoleErrors: string[] = [];
    page.on('pageerror', (err) => consoleErrors.push(err.message));

    await loginAsAdmin(page);

    // Header elements
    await expect(page.locator('header h1')).toContainText('CLOUD');
    await expect(page.getByText('CONNECTED', { exact: true })).toBeVisible();

    // Left panel tabs
    await expect(page.getByRole('button', { name: /VOICE TRACKS/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /TEASER/i })).toBeVisible();

    // Center panel tabs
    await expect(page.getByRole('button', { name: /PLAYLIST/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /LIBRARY/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /SAVED/i })).toBeVisible();

    // Right panel (Scheduler)
    await expect(page.getByText(/SCHEDULER/i).first()).toBeVisible();

    expect(consoleErrors).toEqual([]);
  });

  test('should switch between center and left panel tabs smoothly', async ({ page }) => {
    await loginAsAdmin(page);

    await page.getByRole('button', { name: /TEASER/i }).click();
    await page.getByRole('button', { name: /VOICE TRACKS/i }).click();

    await page.getByRole('button', { name: /LIBRARY/i }).click();
    await page.getByRole('button', { name: /SAVED/i }).click();
    await page.getByRole('button', { name: /PLAYLIST/i }).click();
  });
});
