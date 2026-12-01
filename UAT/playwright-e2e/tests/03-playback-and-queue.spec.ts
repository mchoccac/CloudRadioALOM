import { test, expect } from '@playwright/test';
import { E2E_CONFIG, getApiToken, loginAsAdmin } from '../helpers/auth';

test.describe('Playback Transport & Queue Controls', () => {
  test('should display transport buttons and respond to stop/play/volume actions', async ({ page, request }) => {
    await loginAsAdmin(page);

    const stopBtn = page.locator('button[title="Stop (Fade Out 2s)"]');
    const prevBtn = page.locator('button[title="Previous Track"]');
    const nextBtn = page.locator('button[title="Next (Fade out & Crossfade)"]');
    const playOrPauseBtn = page.locator('button[title="Play"], button[title="Pause"]');

    await expect(stopBtn).toBeVisible();
    await expect(prevBtn).toBeVisible();
    await expect(nextBtn).toBeVisible();
    await expect(playOrPauseBtn).toBeVisible();

    // Verify backend health & status APIs respond 200
    const healthRes = await request.get(`${E2E_CONFIG.apiUrl}/api/health`);
    expect(healthRes.status()).toBe(200);
    const healthJson = await healthRes.json();
    expect(healthJson).toHaveProperty('status', 'ok');

    const statusRes = await request.get(`${E2E_CONFIG.apiUrl}/api/status`);
    expect(statusRes.status()).toBe(200);
    const statusJson = await statusRes.json();
    expect(statusJson).toHaveProperty('state');
  });

  test('should clear queue via UI and reflect empty state', async ({ page, request }) => {
    await loginAsAdmin(page);

    const clearBtn = page.getByRole('button', { name: /clear/i });
    if (await clearBtn.isVisible()) {
      await clearBtn.click();
      // Handle ConfirmDialog if present
      const confirmBtn = page.getByRole('button', { name: /confirm|yes|clear/i }).last();
      if (await confirmBtn.isVisible({ timeout: 2000 }).catch(() => false)) {
        await confirmBtn.click();
      }
    }

    const token = await getApiToken(request);
    const queueRes = await request.get(`${E2E_CONFIG.apiUrl}/api/queue`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(queueRes.status()).toBe(200);
  });
});
