import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Fase 2: Studio Controllers (Web MIDI & Hotkeys)', () => {
  test('should open Studio Controllers panel, persist hotkey mapping, and support mocked Web MIDI', async ({ page }) => {
    await page.addInitScript(() => {
      (navigator as any).requestMIDIAccess = async () => ({
        inputs: new Map([
          ['mock-1', { name: 'Mock Studio MIDI', onmidimessage: null }],
        ]),
      });
    });

    await loginAsAdmin(page);
    await openSettingsPanel(page, 'Controllers...');

    await expect(page.getByText(/Web MIDI & Studio Hotkeys/i)).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(/Web MIDI API: Available/i)).toBeVisible();

    // Auto-save triggers automatically when toggling hotkeys/MIDI without manual Save button
    const putPromise = page.waitForResponse(
      (res) => res.url().includes('/api/settings/controllers') && res.request().method() === 'PUT' && res.status() === 200
    );
    await page.getByLabel(/Hotkeys/i).click();
    await putPromise;
    await expect(page.getByTestId('restore-defaults-btn')).toBeVisible();
    // Restore original state
    const restorePut = page.waitForResponse(
      (res) => res.url().includes('/api/settings/controllers') && res.request().method() === 'PUT' && res.status() === 200
    );
    await page.getByLabel(/Hotkeys/i).click();
    await restorePut;
  });
});
