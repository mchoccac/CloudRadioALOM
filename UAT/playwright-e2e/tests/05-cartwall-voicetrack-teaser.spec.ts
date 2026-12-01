import { test, expect } from '@playwright/test';
import { E2E_CONFIG, getApiToken, loginAsAdmin } from '../helpers/auth';

test.describe('Cart Wall, Voice Tracks & Teasers', () => {
  test('should render Cart Wall and verify configs API', async ({ page, request }) => {
    const errors: string[] = [];
    page.on('pageerror', (err) => errors.push(err.message));

    await loginAsAdmin(page);
    const token = await getApiToken(request);

    const cwRes = await request.get(`${E2E_CONFIG.apiUrl}/api/cartwall/configs`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(cwRes.status()).toBe(200);

    await expect(page.getByText(/CART WALL/i).first()).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('should switch between Voice Tracks and Teaser tabs and query endpoints', async ({ page, request }) => {
    await loginAsAdmin(page);
    const token = await getApiToken(request);

    await page.getByRole('button', { name: /VOICE TRACKS/i }).click();
    const vtRes = await request.get(`${E2E_CONFIG.apiUrl}/api/voicetrack/`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(vtRes.status()).toBe(200);

    await page.getByRole('button', { name: /TEASER/i }).click();
    const teaserRes = await request.get(`${E2E_CONFIG.apiUrl}/api/auto-dj/teasers`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(teaserRes.status()).toBe(200);
  });
});
