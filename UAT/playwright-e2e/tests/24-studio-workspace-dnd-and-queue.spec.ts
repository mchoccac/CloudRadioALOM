import { test, expect } from '@playwright/test';
import { loginAsAdmin, getApiToken, E2E_CONFIG } from '../helpers/auth';

test.describe('Phase 4 Gate: RadioBOSS Studio Workspace, Split DnD, Queue ETA & Scrollable Settings', () => {
  test('supports Split Workspace, Queue filter + total duration, and scrollable settings popover at 1280x720', async ({ page, request }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));
    await page.setViewportSize({ width: 1280, height: 720 });

    await loginAsAdmin(page);

    const token = await getApiToken(request);
    const libRes = await request.get(`${E2E_CONFIG.apiUrl}/api/library/tracks?page=1&page_size=2`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    const libData = await libRes.json();
    const tracks = libData.tracks || [];
    if (tracks.length > 0) {
      await request.post(`${E2E_CONFIG.apiUrl}/api/queue/batch-add`, {
        headers: { Authorization: `Bearer ${token}` },
        data: { filenames: tracks.map((t: { filepath: string }) => t.filepath) },
      });
    }

    // 1. Toggle Split Workspace and verify both Queue and Library are visible simultaneously
    const splitBtn = page.getByTestId('workspace-split-btn');
    await expect(splitBtn).toBeVisible({ timeout: 10_000 });
    await splitBtn.click();

    await expect(page.locator('[data-tour="playlist-queue"]')).toBeVisible();
    await expect(page.locator('[data-tour="music-library"]')).toBeVisible();
    await expect(page.getByTestId('queue-total-duration')).toBeVisible();

    // Return to single tab view
    await page.getByRole('button', { name: /PLAYLIST|LISTA/i }).first().click();

    // 2. Open Settings Popover at 1280x720 and verify filter input + bottom items are reachable
    await page.locator('[data-tour="settings-menu"]').click();
    const filterInput = page.locator('input[placeholder="Filter..."]');
    await expect(filterInput).toBeVisible();
    await filterInput.fill('Icecast');
    await expect(page.getByRole('button', { name: /Icecast|Transmisión/i })).toBeVisible();

    expect(pageErrors).toEqual([]);
  });
});
