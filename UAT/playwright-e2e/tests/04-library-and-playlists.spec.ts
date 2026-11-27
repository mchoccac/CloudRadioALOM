import { test, expect } from '@playwright/test';
import { E2E_CONFIG, getApiToken, loginAsAdmin } from '../helpers/auth';

test.describe('Music Library & Saved Playlists', () => {
  test('should load Music Library tab and query tracks API', async ({ page, request }) => {
    await loginAsAdmin(page);
    const token = await getApiToken(request);

    await page.getByRole('button', { name: /LIBRARY/i }).click();

    const libRes = await request.get(`${E2E_CONFIG.apiUrl}/api/library/tracks?page=1&page_size=50`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(libRes.status()).toBe(200);
    const libData = await libRes.json();
    expect(libData).toHaveProperty('tracks');
    expect(Array.isArray(libData.tracks)).toBeTruthy();

    // Search input should be usable
    const searchInput = page.locator('input[placeholder*="Search" i]').first();
    if (await searchInput.isVisible()) {
      await searchInput.fill('test');
      await searchInput.fill('');
    }
  });

  test('should create, list, and delete a playlist via Saved Playlists flow', async ({ page, request }) => {
    const token = await getApiToken(request);
    const authHeaders = { Authorization: `Bearer ${token}` };
    const playlistName = `E2E_Playlist_${Date.now()}`;
    const createRes = await request.post(`${E2E_CONFIG.apiUrl}/api/playlists`, {
      params: { name: playlistName, description: 'Created by Playwright E2E' },
      headers: authHeaders,
    });
    expect(createRes.ok()).toBeTruthy();
    const created = await createRes.json();

    try {
      await loginAsAdmin(page);
      await page.getByRole('button', { name: /SAVED/i }).click();
      await expect(page.getByText(playlistName)).toBeVisible({ timeout: 10_000 });
    } finally {
      await request.delete(`${E2E_CONFIG.apiUrl}/api/playlists/${created.id}`, {
        headers: authHeaders,
      });
    }
  });
});
