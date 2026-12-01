import { test, expect } from '@playwright/test';
import { E2E_CONFIG, loginAsAdmin, lockScreen, unlockWithPin } from '../helpers/auth';

test.describe('Authentication & Lock Screen', () => {
  test('should reject invalid credentials on login screen', async ({ page }) => {
    await page.goto('/');
    await page.locator('#username').fill(E2E_CONFIG.username);
    await page.locator('#password').fill('wrong-password-123');
    await page.getByRole('button', { name: 'Sign In' }).click();

    await expect(page.locator('.text-red-600, .text-red-400')).toBeVisible({ timeout: 10_000 });
    await expect(page.locator('button[title="Lock Screen"]')).toBeHidden();
  });

  test('should login with default admin credentials and persist session on reload', async ({ page }) => {
    await loginAsAdmin(page);

    await page.reload();
    await expect(page.locator('button[title="Lock Screen"]')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('CONNECTED', { exact: true })).toBeVisible({ timeout: 15_000 });
  });

  test('should lock screen and unlock with PIN 1234', async ({ page }) => {
    await loginAsAdmin(page);
    await lockScreen(page);
    await unlockWithPin(page, E2E_CONFIG.pin);
    await expect(page.locator('button[title="Lock Screen"]')).toBeVisible();
  });

  test('should lock screen and unlock with password', async ({ page }) => {
    await loginAsAdmin(page);
    await lockScreen(page);

    const switchToPw = page.getByRole('button', { name: /password/i });
    if (await switchToPw.isVisible()) {
      await switchToPw.click();
    }

    const pwInput = page.locator('.fixed input[type="password"]');
    await pwInput.fill(E2E_CONFIG.password);
    await page.locator('.fixed').getByRole('button', { name: /unlock/i }).click();

    await expect(page.getByRole('heading', { name: 'Screen Locked' })).toBeHidden({ timeout: 10_000 });
  });

  test('should logout and return to login screen', async ({ page }) => {
    await loginAsAdmin(page);
    await page.locator('button[title="Logout"]').click();
    await expect(page.locator('#username')).toBeVisible({ timeout: 10_000 });
  });
});
