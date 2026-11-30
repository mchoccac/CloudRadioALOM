import { test, expect } from '@playwright/test';
import { loginAsAdmin, openSettingsPanel } from '../helpers/auth';

test.describe('Fase 5: Dynamic TTS Bulletins & TuneIn/RDS', () => {
  test('should show Dynamic News & Weather Bulletin in TimeTempPanel and TuneIn/RDS in BroadcastPanel', async ({ page }) => {
    await loginAsAdmin(page);

    await openSettingsPanel(page, 'Time & Temp...');
    await expect(page.getByRole('button', { name: /Preview Dynamic Bulletin/i })).toBeVisible({ timeout: 10_000 });
    await page.keyboard.press('Escape');

    await openSettingsPanel(page, 'Icecast Broadcast...');
    await expect(page.getByText(/TuneIn AIR & RDS\/RBDS Output/i)).toBeVisible({ timeout: 10_000 });
    await page.getByRole('button', { name: /Save Broadcast Outputs/i }).click();
  });
});
