import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

const SETTINGS_PANELS = [
  { menu: 'Auto-DJ...', title: 'Intelligent Auto-DJ' },
  { menu: 'Crossfades...', title: 'Crossfade Settings' },
  { menu: 'Microphone...', title: 'Microphone Settings' },
  { menu: 'Library...', title: 'Library Settings' },
  { menu: 'Silence Detector...', title: 'Silence Detector' },
  { menu: 'FX...', title: 'FX - DSP Effects' },
  { menu: 'Waveform...', title: 'Waveform Display' },
  { menu: 'Reports & Audit...', title: 'Reports & Audit' },
  { menu: 'Stream Recordings...', title: 'Stream Recordings' },
  { menu: 'Network Relay...', title: 'Network Relay' },
  { menu: 'Icecast Broadcast...', title: 'Icecast Broadcast' },
  { menu: 'Time & Temp...', title: 'Time & Temperature Announcer' },
  { menu: 'RSS Feeds...', title: 'RSS Feed Manager' },
  { menu: 'Troubleshooting...', title: 'Troubleshooting' },
];

test.describe('Settings Drawers & Admin Panel', () => {
  test('should open Admin Panel and display admin user', async ({ page }) => {
    await loginAsAdmin(page);

    await page.locator('button[title="Admin Panel"]').click();
    await expect(page.getByRole('button', { name: /users/i }).first()).toBeVisible({ timeout: 10_000 });
    await page.getByRole('button', { name: /users/i }).first().click();
    await expect(page.getByText('admin').first()).toBeVisible({ timeout: 10_000 });
  });

  test('should open all 14 Settings panels without JS errors or 5xx responses', async ({ page }) => {
    const serverErrors: string[] = [];
    const pageErrors: string[] = [];

    page.on('response', (res) => {
      if (res.status() >= 500) {
        serverErrors.push(`${res.status()} ${res.url()}`);
      }
    });
    page.on('pageerror', (err) => pageErrors.push(err.message));

    await loginAsAdmin(page);

    for (const panel of SETTINGS_PANELS) {
      await openSettingsPanel(page, panel.menu);
      await expect(page.getByText(panel.title, { exact: true }).first()).toBeVisible({ timeout: 10_000 });
      await page.keyboard.press('Escape');
      // Close drawer if Escape didn't close it
      const closeBtn = page.locator('button[aria-label="Close"], button:has-text("✕")').first();
      if (await closeBtn.isVisible().catch(() => false)) {
        await closeBtn.click();
      }
    }

    expect(serverErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});
