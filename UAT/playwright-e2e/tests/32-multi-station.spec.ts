import { test, expect } from '@playwright/test';
import { loginAsAdmin } from '../helpers/auth';

test.describe('Phase 6: Multi-Station (Multi-Tenant) Architecture', () => {
  test('creates a second station in AdminPanel, switches via StationSwitcher, and loads /embed/<slug>', async ({ page, request }) => {
    const pageErrors: string[] = [];
    const serverErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('response', (res) => {
      if (res.status() >= 500) {
        serverErrors.push(`${res.status()} ${res.url()}`);
      }
    });

    const slug = `e2e-fm-${Date.now()}`;
    await loginAsAdmin(page);

    // 1. Open AdminPanel -> Stations tab
    await page.getByTitle(/Admin Panel|Panel de Administración/i).click();
    await page.getByTestId('admin-stations-tab').click();

    // 2. Create second station
    await page.getByTestId('station-slug-input').fill(slug);
    await page.getByTestId('station-name-input').fill('E2E Test FM');
    await page.getByTestId('create-station-btn').click();

    await expect(page.getByTestId(`station-row-${slug}`)).toBeVisible({ timeout: 8_000 });

    // Close Admin drawer
    await page.keyboard.press('Escape');

    // 3. Switcher shows the new station and allows switching
    const switcher = page.getByTestId('station-switcher');
    await expect(switcher).toBeVisible({ timeout: 5_000 });
    const option = switcher.locator('option', { hasText: slug });
    const val = await option.getAttribute('value');
    expect(val).toBeTruthy();
    await switcher.selectOption(val!);

    // Switch back to default station (id=1) before visiting /embed
    await switcher.selectOption('1');

    // 4. Visit public /embed/<slug>
    await page.goto(`/embed/${slug}?theme=dark&lang=en`);
    await expect(page.getByTestId('embed-widget')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('embed-station-slug')).toContainText(`/${slug}`);

    // Cleanup created station via API
    const apiBase = process.env.E2E_API_URL || 'http://localhost:8000';
    const loginRes = await request.post(`${apiBase}/api/auth/login`, {
      data: {
        username: process.env.E2E_USERNAME || 'admin',
        password: process.env.E2E_PASSWORD || 'admin',
      },
    });
    if (loginRes.ok()) {
      const { access_token } = await loginRes.json();
      await request.delete(`${apiBase}/api/stations/${val}`, {
        headers: { Authorization: `Bearer ${access_token}` },
      });
    }

    expect(serverErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});
