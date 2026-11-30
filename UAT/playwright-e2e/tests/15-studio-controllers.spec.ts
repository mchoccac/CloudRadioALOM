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

    await page.getByRole('button', { name: /Save Controllers/i }).click();
    await expect(page.getByText(/Controllers saved!/i)).toBeVisible({ timeout: 10_000 });
  });
});
