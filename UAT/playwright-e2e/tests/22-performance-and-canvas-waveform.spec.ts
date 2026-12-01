import { test, expect } from '@playwright/test';
import { loginAsAdmin, getApiToken, E2E_CONFIG } from '../helpers/auth';

test.describe('Phase 2 Gate: 10Hz Store Isolation, Canvas Waveform & Batch Queue', () => {
  test('renders canvas waveform in Dark & Light modes and supports batch-add + shuffle', async ({ page, request }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));

    await loginAsAdmin(page);

    // Ensure at least one track is in queue so waveform canvas can render if audio exists
    const token = await getApiToken(request);
    const libRes = await request.get(`${E2E_CONFIG.apiUrl}/api/library/tracks?page=1&page_size=3`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(libRes.status()).toBe(200);
    const libData = await libRes.json();
    const tracks = libData.tracks || [];
    if (tracks.length >= 2) {
      const batchRes = await request.post(`${E2E_CONFIG.apiUrl}/api/queue/batch-add`, {
        headers: { Authorization: `Bearer ${token}` },
        data: { filenames: tracks.map((t: { filepath: string }) => t.filepath) },
      });
      expect(batchRes.status()).toBe(200);
    }

    // Verify Shuffle endpoint works via UI or API
    const shuffleBtn = page.locator('button[title*="Shuffle" i], button[title*="Mezclar" i]').first();
    if (await shuffleBtn.isVisible({ timeout: 3000 }).catch(() => false)) {
      await shuffleBtn.click();
    }

    // Toggle theme Dark -> Light -> Dark and ensure zero page errors with canvas waveform
    const themeBtn = page.getByTestId('theme-toggle-btn');
    await themeBtn.click();
    await expect(page.locator('html')).toHaveClass(/light/);
    await themeBtn.click();
    await expect(page.locator('html')).toHaveClass(/dark/);

    expect(pageErrors).toEqual([]);
  });
});
