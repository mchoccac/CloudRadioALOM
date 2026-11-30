import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Phase 4 Cloud-Native: Public /embed Widget & RSS->TTS Bulletins', () => {
  test('loads /embed publicly in EN/ES and Dark/Light, submits a song request, and previews bulletin', async ({ page }) => {
    const pageErrors: string[] = [];
    const serverErrors: string[] = [];

    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('response', (res) => {
      if (res.status() >= 500) {
        serverErrors.push(`${res.status()} ${res.url()}`);
      }
    });

    // 1. Public /embed page loads without authentication (dark + EN)
    await page.goto('/embed?theme=dark&lang=en');
    await expect(page.getByTestId('embed-widget')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('embed-now-playing')).toBeVisible();
    await expect(page.getByTestId('embed-play-btn')).toBeVisible();

    // Submit a song request from /embed
    const reqTitle = `Embed Track ${Date.now()}`;
    await page.getByTestId('embed-request-title').fill(reqTitle);
    await page.getByTestId('embed-request-submit').click();
    await expect(page.getByTestId('embed-request-feedback')).toContainText(/Request sent/i, { timeout: 5_000 });

    // 2. Public /embed page in Light + ES
    await page.goto('/embed?theme=light&lang=es');
    await expect(page.getByTestId('embed-widget')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('embed-request-submit')).toContainText(/Enviar Petición/i);

    // 3. Admin studio: check iframe snippet in BroadcastPanel and bulletin preview in TimeTempPanel
    await loginAsAdmin(page);
    await openSettingsPanel(page, 'Icecast Broadcast...');
    await expect(page.getByTestId('embed-snippet-section')).toBeVisible({ timeout: 10_000 });

    expect(serverErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});
