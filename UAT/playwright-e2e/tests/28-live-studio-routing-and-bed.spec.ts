import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Phase 2 Live Studio: Mic Bed, Audio Routing (setSinkId) & Auto Intro', () => {
  test('configures Mic Bed, Main/PFL output routing, and Auto Intro without console/server errors', async ({ page }) => {
    const pageErrors: string[] = [];
    const serverErrors: string[] = [];

    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('response', (res) => {
      if (res.status() >= 500) {
        serverErrors.push(`${res.status()} ${res.url()}`);
      }
    });

    await loginAsAdmin(page);

    // 1. Microphone Panel: Mic Bed + Audio Output Routing (setSinkId)
    await openSettingsPanel(page, 'Microphone...');
    const bedSection = page.getByTestId('mic-bed-section');
    await expect(bedSection).toBeVisible({ timeout: 10_000 });

    const routingSection = page.getByTestId('audio-routing-section');
    await expect(routingSection).toBeVisible();
    await expect(page.getByTestId('main-output-select')).toBeVisible();
    await expect(page.getByTestId('pfl-output-select')).toBeVisible();

    const bedCheckbox = page.getByTestId('mic-bed-enable');
    const wasBed = await bedCheckbox.isChecked();
    await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/settings/mic') && r.request().method() === 'PUT'),
      bedCheckbox.setChecked(!wasBed),
    ]);
    await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/settings/mic') && r.request().method() === 'PUT'),
      bedCheckbox.setChecked(wasBed),
    ]);

    await page.keyboard.press('Escape');
    const closeBtn = page.locator('button[aria-label="Close"], button:has-text("✕")').first();
    if (await closeBtn.isVisible().catch(() => false)) {
      await closeBtn.click();
    }

    // 2. Crossfade Panel: Auto Intro settings
    await openSettingsPanel(page, 'Crossfades...');
    const autoIntroSection = page.getByTestId('auto-intro-section');
    await expect(autoIntroSection).toBeVisible({ timeout: 10_000 });

    await page.getByTestId('auto-intro-save-btn').click();
    await expect(page.getByText(/Auto Intro settings saved|Ajustes de Auto Intro guardados/)).toBeVisible({ timeout: 5_000 });

    expect(serverErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});
