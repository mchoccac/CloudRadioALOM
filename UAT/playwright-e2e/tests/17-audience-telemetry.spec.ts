import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Fase 4: Audience Telemetry & Cloud Backup', () => {
  test('should display Audience & S3 tab inside Reports & Audit panel', async ({ page }) => {
    await loginAsAdmin(page);
    await openSettingsPanel(page, 'Reports & Audit...');

    await page.getByRole('button', { name: /Audience & S3/i }).click();
    await expect(page.getByText(/CURRENT LISTENERS/i)).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(/Cloud Backup \(S3 \/ MinIO\)/i)).toBeVisible();
  });
});
