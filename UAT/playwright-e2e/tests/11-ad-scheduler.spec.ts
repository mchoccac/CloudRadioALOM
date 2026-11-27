import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Ad Scheduler (Fase 3)', () => {
  test('should open Ad Scheduler panel and switch between Campaigns, Time Slots, and Proof of Performance', async ({ page }) => {
    await loginAsAdmin(page);
    await openSettingsPanel(page, 'Ad Scheduler...');

    await expect(page.getByText('Ad Scheduler', { exact: true }).first()).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('New Ad Campaign')).toBeVisible({ timeout: 10_000 });

    await page.getByRole('button', { name: /Time Slots/i }).click();
    await expect(page.getByText(/New Commercial Block/i)).toBeVisible();

    await page.getByRole('button', { name: /Proof of Performance/i }).click();
    await expect(page.getByText(/Proof of Performance Certificate/i)).toBeVisible();
  });
});
