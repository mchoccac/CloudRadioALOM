import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Fase 5: Multiband Broadcast DSP & FM Presets', () => {
  test('Broadcast FM Presets and Multiband Broadcast controls work in FxPanel', async ({ page }) => {
    await loginAsAdmin(page);
    await openSettingsPanel(page, 'FX...');

    await expect(page.getByText(/Broadcast FM Presets/i)).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('Multiband Broadcast')).toBeVisible({ timeout: 10_000 });

    await page.getByRole('button', { name: 'FM Pop/Hit' }).click();
    await expect(page.getByText(/Preset "FM Pop\/Hit" applied!/i)).toBeVisible({ timeout: 10_000 });

    // Restore defaults via Reset button
    await page.getByRole('button', { name: /Reset/i }).first().click();
    await page.getByRole('button', { name: /Yes, Reset/i }).click();
    await expect(page.getByText(/Reset to defaults!/i)).toBeVisible({ timeout: 10_000 });
  });
});
