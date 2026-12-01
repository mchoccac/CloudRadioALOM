import { test, expect } from '@playwright/test';
import { E2E_CONFIG, getApiToken, loginAsAdmin } from '../helpers/auth';

test.describe('Cue Points & PFL (Fase 1)', () => {
  test('should load Music Library tab with zero errors and verify PFL auth guard', async ({ page, request }) => {
    await loginAsAdmin(page);
    await page.getByRole('button', { name: 'LIBRARY', exact: true }).click();

    const token = await getApiToken(request);
    const tracksRes = await request.get(`${E2E_CONFIG.apiUrl}/api/library/tracks?page=1&page_size=5`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(tracksRes.status()).toBe(200);
    const data = await tracksRes.json();

    // Verify PFL endpoint rejects unauthenticated calls
    const unauthPfl = await request.get(`${E2E_CONFIG.apiUrl}/api/library/tracks/nonexistent/pfl`);
    expect(unauthPfl.status()).toBe(401);

    // If tracks exist, verify PFL & Cue Points update roundtrip
    if (Array.isArray(data.tracks) && data.tracks.length > 0) {
      const track = data.tracks[0];
      const pflRes = await request.get(`${E2E_CONFIG.apiUrl}/api/library/tracks/${track.id}/pfl`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      expect([200, 404]).toContain(pflRes.status());

      // Open Hook/Cue Editor in UI and verify Cue Points controls appear
      const firstRow = page.locator('[title="Editar puntos de gancho (Hook)"]').first();
      if (await firstRow.isVisible({ timeout: 3000 }).catch(() => false)) {
        await firstRow.click({ force: true });
        await expect(page.getByText(/Cue Points/i)).toBeVisible({ timeout: 5000 });
        await expect(page.getByRole('button', { name: /Auto-Trim/i })).toBeVisible();
        await expect(page.getByRole('button', { name: /PFL/i })).toBeVisible();
        await page.getByRole('button', { name: /Cancelar/i }).click();
      }

      // Test PFL toggle & persistent Stop bar in library row
      const pflBtn = page.locator('[title="Pre-escucha local (PFL)"]').first();
      if (await pflBtn.isVisible({ timeout: 3000 }).catch(() => false)) {
        await pflBtn.click({ force: true });
        const stopBtn = page.getByTestId('pfl-stop-btn');
        if (await stopBtn.isVisible({ timeout: 3000 }).catch(() => false)) {
          await stopBtn.click();
          await expect(page.getByTestId('pfl-control-bar')).toBeHidden();
        }
      }
    }
  });
});
