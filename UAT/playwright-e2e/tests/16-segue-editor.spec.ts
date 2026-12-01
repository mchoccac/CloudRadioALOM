import { test, expect } from '@playwright/test';
import { E2E_CONFIG, getApiToken, loginAsAdmin } from '../helpers/auth';

test.describe('Fase 3: Visual Segue Editor', () => {
  test('should open Visual Segue Editor modal from queue and save transition', async ({ page, request }) => {
    const token = await getApiToken(request);
    const authHeaders = { Authorization: `Bearer ${token}` };

    // Ensure at least one valid file from /api/files is in Redis queue
    const filesRes = await request.get(`${E2E_CONFIG.apiUrl}/api/files`, { headers: authHeaders });
    const files = (await filesRes.json()).files || [];
    const candidate = files[0]?.filename || files[0]?.filepath;
    test.skip(!candidate, 'No audio files in /api/files for segue test');

    const addRes = await request.post(`${E2E_CONFIG.apiUrl}/api/add_to_queue`, {
      headers: authHeaders,
      data: { filename: candidate },
    });
    expect(addRes.ok()).toBeTruthy();

    await loginAsAdmin(page);
    const segueBtn = page.locator('button[title="Open Segue Editor"]').first();
    await expect(segueBtn).toBeVisible({ timeout: 10_000 });
    await segueBtn.click();

    await expect(page.getByText(/Visual Segue Editor/i)).toBeVisible({ timeout: 10_000 });
    await page.getByRole('button', { name: /Save Segue/i }).click();
    await expect(page.getByText(/Segue transition saved!/i)).toBeVisible({ timeout: 10_000 });
  });
});
