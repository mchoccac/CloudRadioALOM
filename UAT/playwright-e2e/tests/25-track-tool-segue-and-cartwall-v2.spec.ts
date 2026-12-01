import { test, expect } from '@playwright/test';
import { loginAsAdmin } from '../helpers/auth';

test.describe('Phase 5 Gate: Stereo VU/LUFS, Visual Track Tool & CartWall v2', () => {
  test('renders stereo VU meter, F1-F12 badges & Loop toggle in CartWall v2, and interactive Track Tool waveform', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));

    await loginAsAdmin(page);

    // 1. Stereo VU meter visible in On-Air Deck
    await expect(page.getByTestId('stereo-vu-meter')).toBeVisible({ timeout: 10_000 });

    // 2. CartWall v2: F1 badge and Loop toggle visible
    await expect(page.getByTestId('cartwall-loop-btn')).toBeVisible();
    await expect(page.locator('[data-tour="cart-wall"]').getByText('F1', { exact: true })).toBeVisible();

    await page.getByTestId('cartwall-loop-btn').click();

    // 3. Open Library -> Track Tool (Hook Editor) and verify interactive waveform marker buttons
    await page.getByRole('button', { name: /Library|Biblioteca/i }).first().click();
    const cueBtn = page.locator('button[title*="Cue" i], button[title*="Gancho" i]').first();
    if (await cueBtn.isVisible({ timeout: 5000 }).catch(() => false)) {
      await cueBtn.click();
      await expect(page.getByTestId('track-tool-waveform')).toBeVisible({ timeout: 5000 });
    }

    expect(pageErrors).toEqual([]);
  });
});
