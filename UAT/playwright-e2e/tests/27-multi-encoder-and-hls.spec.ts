import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Phase 1 Broadcast Pro: Multi-Encoder & HLS Output', () => {
  test('manages multi-encoder destinations and HLS settings in BroadcastPanel without console errors', async ({ page }) => {
    const pageErrors: string[] = [];
    const serverErrors: string[] = [];

    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('response', (res) => {
      if (res.status() >= 500) {
        serverErrors.push(`${res.status()} ${res.url()}`);
      }
    });

    await loginAsAdmin(page);
    await openSettingsPanel(page, 'Icecast Broadcast...');

    const multiEncSection = page.getByTestId('multi-encoder-section');
    await expect(multiEncSection).toBeVisible({ timeout: 10_000 });

    // Create a new encoder destination
    const encName = `E2E-AAC-${Date.now()}`;
    await multiEncSection.locator('input[placeholder="Name"], input[placeholder="Nombre"]').first().fill(encName);
    await page.getByTestId('add-encoder-btn').click();

    await expect(multiEncSection.getByText(new RegExp(encName))).toBeVisible({ timeout: 5_000 });

    // Delete the created encoder to leave state clean
    const row = multiEncSection.locator('[data-testid^="encoder-row-"]', { hasText: encName });
    await row.locator('button[title="Delete"]').click();
    await expect(multiEncSection.getByText(new RegExp(encName))).toHaveCount(0, { timeout: 5_000 });

    // Toggle HLS setting and save, then disable again
    const hlsSection = page.getByTestId('hls-settings-section');
    await expect(hlsSection).toBeVisible();
    const hlsCheckbox = page.getByTestId('hls-enable-checkbox');
    const wasChecked = await hlsCheckbox.isChecked();

    await hlsCheckbox.setChecked(!wasChecked);
    await page.getByTestId('hls-save-btn').click();
    await expect(page.getByText(/HLS settings saved|Ajustes HLS guardados/)).toBeVisible({ timeout: 5_000 });

    // Restore original HLS state
    await hlsCheckbox.setChecked(wasChecked);
    await page.getByTestId('hls-save-btn').click();

    expect(serverErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});
