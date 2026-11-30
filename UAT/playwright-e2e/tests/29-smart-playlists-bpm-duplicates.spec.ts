import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Phase 3 Smart Library & Auto-DJ Pro: Smart Playlists, Duplicates & BPM Scan', () => {
  test('opens Duplicates modal, creates a Smart Playlist, and checks BPM scan button', async ({ page }) => {
    const pageErrors: string[] = [];
    const serverErrors: string[] = [];

    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('response', (res) => {
      if (res.status() >= 500) {
        serverErrors.push(`${res.status()} ${res.url()}`);
      }
    });

    await loginAsAdmin(page);

    // 1. Switch to Library tab and open Duplicates Detector modal
    await page.getByRole('button', { name: /^LIBRARY$|^BIBLIOTECA$/i }).first().click();
    await page.getByTestId('open-duplicates-btn').click();
    const dupModal = page.getByTestId('duplicates-modal');
    await expect(dupModal).toBeVisible({ timeout: 5_000 });
    await dupModal.locator('button:has-text("✕")').click();
    await expect(dupModal).toHaveCount(0);

    // 2. Switch to Saved Playlists tab & create a Smart Playlist
    await page.getByRole('button', { name: /^SAVED$|^GUARDADAS$/i }).first().click();
    await page.getByTestId('new-smart-playlist-btn').click();
    await expect(page.getByTestId('smart-playlist-form')).toBeVisible({ timeout: 5_000 });

    const smartName = `E2E Smart ${Date.now()}`;
    await page.getByTestId('smart-name-input').fill(smartName);
    await page.getByTestId('smart-create-submit').click();
    await expect(page.getByText(smartName)).toBeVisible({ timeout: 5_000 });

    // 3. Open Library Settings and verify Scan BPM button
    await openSettingsPanel(page, 'Library...');
    await expect(page.getByTestId('scan-bpm-btn')).toBeVisible({ timeout: 10_000 });

    expect(serverErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});
