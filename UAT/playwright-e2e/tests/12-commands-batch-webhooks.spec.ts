import { test, expect } from '@playwright/test';
import { E2E_CONFIG, loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Scheduler Commands, Batch & Metadata Webhooks (Fase 4)', () => {
  test('should show new Scheduler commands and Broadcast Webhooks UI + public widget APIs', async ({ page, request }) => {
    await loginAsAdmin(page);

    // 1. Public widget endpoints should respond 200 without auth
    const npRes = await request.get(`${E2E_CONFIG.apiUrl}/api/public/now-playing`);
    expect(npRes.status()).toBe(200);
    const histRes = await request.get(`${E2E_CONFIG.apiUrl}/api/public/history?limit=5`);
    expect(histRes.status()).toBe(200);

    // 2. Scheduler modal should list new commands
    await page.locator('button[title="Add scheduled event"]').click();
    await expect(page.locator('select option[value="enable_autodj"]')).toBeAttached();
    await expect(page.locator('select option[value="scan_library"]')).toBeAttached();
    await page.getByRole('button', { name: 'Cancel' }).click();

    // 3. BroadcastPanel should display External Metadata Webhooks section
    await openSettingsPanel(page, 'Icecast Broadcast...');
    await expect(page.getByText(/External Metadata Webhooks/i)).toBeVisible({ timeout: 10_000 });
  });
});
