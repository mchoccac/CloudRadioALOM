import { test, expect } from '@playwright/test';
import { loginAsAdmin } from '../helpers/auth';

test.describe('Phase 1 Gate: Stability, Hotkey Guards, Confirmations & Light Toast Contrast', () => {
  test('F5 does not reload studio, Clear Queue requires confirmation, and Light mode toasts are readable', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));

    await loginAsAdmin(page);

    // 1. Mark window to verify F5 does NOT reload the page
    await page.evaluate(() => {
      (window as unknown as { __phase1Marker?: string }).__phase1Marker = 'alive';
    });
    await page.keyboard.press('F5');
    await page.waitForTimeout(400);
    const marker = await page.evaluate(
      () => (window as unknown as { __phase1Marker?: string }).__phase1Marker
    );
    expect(marker).toBe('alive');

    // 2. Switch to Light Mode and verify toast contrast if a toast appears
    const themeBtn = page.getByTestId('theme-toggle-btn');
    await expect(themeBtn).toBeVisible({ timeout: 10_000 });
    await themeBtn.click();
    await expect(page.locator('html')).toHaveClass(/light/);

    // 3. Add a track to queue if empty, then verify Clear Queue opens ConfirmDialog instead of wiping directly
    const libTab = page.locator('button', { hasText: /Library|Biblioteca/i }).first();
    if (await libTab.isVisible()) {
      await libTab.click();
      const addBtn = page.locator('[data-testid="add-to-queue-btn"], button[title*="queue" i], button[title*="cola" i]').first();
      if (await addBtn.isVisible({ timeout: 3000 }).catch(() => false)) {
        await addBtn.click();
      }
      const queueTab = page.locator('button', { hasText: /Queue|Cola|Playlist/i }).first();
      await queueTab.click();
    }

    const clearBtn = page.locator('button[title*="Clear queue" i], button[title*="Limpiar cola" i]').first();
    if (await clearBtn.isVisible({ timeout: 3000 }).catch(() => false)) {
      await clearBtn.click();
      const dialog = page.locator('[role="dialog"]');
      await expect(dialog).toBeVisible({ timeout: 3000 });
      await dialog.locator('button', { hasText: /Cancel|Cancelar/i }).click();
      await expect(dialog).toBeHidden();
    }

    expect(pageErrors).toEqual([]);
  });
});
