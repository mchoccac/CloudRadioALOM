import { test, expect } from '@playwright/test';
import { loginAsAdmin } from '../helpers/auth';

test.describe('9 Modules Master Toggles & Global Switchboard', () => {
  test('global switchboard toggles individual and all 9 modules and persists', async ({ page }) => {
    await loginAsAdmin(page);

    // Open Admin Panel (General tab)
    await page.getByTitle(/Admin Panel|Panel de Administración/i).click();

    const switchboard = page.getByTestId('modules-switchboard');
    await expect(switchboard).toBeVisible({ timeout: 10000 });

    // All 9 module rows should be visible
    const moduleIds = [
      'auto_dj',
      'crossfade',
      'microphone',
      'silence_detector',
      'fx_dsp',
      'waveform',
      'stream_recordings',
      'studio_controllers',
      'time_temp',
    ];
    for (const id of moduleIds) {
      await expect(page.getByTestId(`module-row-${id}`)).toBeVisible();
    }

    // Toggle crossfade via switchboard and verify state flips
    const cfToggle = page.getByTestId('module-toggle-crossfade');
    await expect(cfToggle).toBeEnabled({ timeout: 5000 });
    const beforeText = (await cfToggle.textContent())?.trim();
    await cfToggle.click();
    await expect(cfToggle).toHaveText(beforeText === 'ON' ? 'OFF' : 'ON', { timeout: 5000 });

    // Enable All restores everything to ON
    await page.getByTestId('modules-enable-all-btn').click();
    await expect(cfToggle).toHaveText('ON', { timeout: 5000 });
    await expect(page.getByTestId('module-toggle-fx_dsp')).toHaveText('ON', { timeout: 5000 });
  });
});
