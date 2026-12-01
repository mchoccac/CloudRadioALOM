import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Auto-DJ Pro Separation & Format Clocks (Fase 2)', () => {
  test('should display separation rules and format clocks in Auto-DJ panel', async ({ page }) => {
    await loginAsAdmin(page);
    await openSettingsPanel(page, 'Auto-DJ...');

    await expect(page.getByText('Intelligent Auto-DJ').first()).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(/Separation Rules/i)).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(/Hourly Format Clocks/i)).toBeVisible({ timeout: 10_000 });
  });
});
