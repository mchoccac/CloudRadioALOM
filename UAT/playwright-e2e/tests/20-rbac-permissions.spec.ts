import { test, expect } from '@playwright/test';
import { E2E_CONFIG, loginAsAdmin } from '../helpers/auth';

test.describe('Phase 4: RBAC Role Presets & Granular Permissions', () => {
  test('should apply Viewer preset in AdminPanel, enforce UI restrictions, and verify 403 on backend', async ({ page }) => {
    const username = `e2e_viewer_${Date.now()}`;
    const password = 'ViewerPass123!';
    let createdUserId: number | null = null;

    await loginAsAdmin(page);
    const adminToken = await page.evaluate(() => localStorage.getItem('alom_access_token'));

    try {
      // 1. Open Admin Panel -> Users -> + Create User -> Verify Role Presets
      await page.getByTitle('Admin Panel').click();
      await page.getByRole('button', { name: 'Users' }).click();
      await page.getByRole('button', { name: '+ Create User' }).click();

      await expect(page.getByText('Role Presets')).toBeVisible();
      await expect(page.getByRole('button', { name: 'On-Air DJ' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Viewer (Read-Only)' })).toBeVisible();

      // Fill username & password, apply Viewer (Read-Only) preset, and create
      await page.getByPlaceholder('Username', { exact: true }).fill(username);
      await page.getByPlaceholder('Password', { exact: true }).fill(password);
      await page.getByRole('button', { name: 'Viewer (Read-Only)' }).click();
      await page.getByRole('button', { name: 'Create User', exact: true }).click();

      await expect(page.getByText(username)).toBeVisible({ timeout: 10_000 });

      // Grab created user ID for guaranteed cleanup
      const usersRes = await page.request.get(`${E2E_CONFIG.apiUrl}/api/users`, {
        headers: { Authorization: `Bearer ${adminToken}` },
      });
      const users = await usersRes.json();
      createdUserId = users.find((u: { username: string; id: number }) => u.username === username)?.id ?? null;

      await page.getByTitle('Close', { exact: true }).click();

      // 2. Logout and login as the Viewer user
      await page.locator('button[title="Logout"]').click();
      await expect(page.locator('#username')).toBeVisible({ timeout: 10_000 });
      await page.locator('#username').fill(username);
      await page.locator('#password').fill(password);
      await page.getByRole('button', { name: 'Sign In' }).click();
      await expect(page.getByText('CONNECTED', { exact: true })).toBeVisible({ timeout: 15_000 });

      // 3. Verify UI capability enforcement
      await expect(page.locator('button[title="Admin Panel"]')).toBeHidden();
      await expect(page.locator('button[title="Play"], button[title="Pause"]')).toBeDisabled();
      await expect(page.locator('button[title="Save playlist"]')).toBeHidden();

      // Settings menu hides restricted panels and keeps Waveform
      await page.locator('[data-tour="settings-menu"]').click();
      await expect(page.getByRole('button', { name: /Waveform/i })).toBeVisible();
      await expect(page.getByRole('button', { name: /Icecast Broadcast/i })).toBeHidden();
      await expect(page.getByRole('button', { name: /Administration/i })).toBeHidden();

      // 4. Verify backend returns 403 Forbidden for restricted action
      const viewerToken = await page.evaluate(() => localStorage.getItem('alom_access_token'));
      const pauseRes = await page.request.post(`${E2E_CONFIG.apiUrl}/api/pause`, {
        headers: { Authorization: `Bearer ${viewerToken}` },
      });
      expect(pauseRes.status()).toBe(403);
    } finally {
      if (createdUserId && adminToken) {
        await page.request.delete(`${E2E_CONFIG.apiUrl}/api/users/${createdUserId}`, {
          headers: { Authorization: `Bearer ${adminToken}` },
        });
      }
    }
  });
});
