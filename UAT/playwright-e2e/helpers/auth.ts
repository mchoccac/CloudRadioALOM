import { Page, APIRequestContext, expect } from '@playwright/test';

export const E2E_CONFIG = {
  baseUrl: process.env.E2E_BASE_URL || 'http://localhost:3000',
  apiUrl: process.env.E2E_API_URL || 'http://localhost:8000',
  username: process.env.E2E_USERNAME || 'admin',
  password: process.env.E2E_PASSWORD || 'admin',
  pin: process.env.E2E_PIN || '1234',
};

/**
 * Logs into Cloud Radio ALOM via the LoginScreen UI and waits for WebSocket connection.
 */
export async function loginAsAdmin(page: Page): Promise<void> {
  await page.goto('/');

  // Wait for either the login form or the authenticated studio header
  const usernameInput = page.locator('#username');
  const lockButton = page.locator('button[title="Lock Screen"]');

  await Promise.race([
    usernameInput.waitFor({ state: 'visible', timeout: 15_000 }),
    lockButton.waitFor({ state: 'visible', timeout: 15_000 }),
  ]);

  if (await usernameInput.isVisible()) {
    await usernameInput.fill(E2E_CONFIG.username);
    await page.locator('#password').fill(E2E_CONFIG.password);
    await page.getByRole('button', { name: 'Sign In' }).click();
  }

  await expect(lockButton).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText('CONNECTED', { exact: true })).toBeVisible({ timeout: 15_000 });
}

/**
 * Locks the UI using the header Lock Screen button.
 */
export async function lockScreen(page: Page): Promise<void> {
  await page.locator('button[title="Lock Screen"]').click();
  await expect(page.getByRole('heading', { name: 'Screen Locked' })).toBeVisible({ timeout: 10_000 });
}

/**
 * Unlocks the LockScreen using the 4-digit PIN keypad or keyboard.
 */
export async function unlockWithPin(page: Page, pin = E2E_CONFIG.pin): Promise<void> {
  for (const digit of pin) {
    const keypadBtn = page.locator('.fixed').getByRole('button', { name: digit, exact: true });
    if (await keypadBtn.isVisible()) {
      await keypadBtn.click();
    } else {
      await page.keyboard.press(digit);
    }
  }
  await expect(page.getByRole('heading', { name: 'Screen Locked' })).toBeHidden({ timeout: 10_000 });
}

/**
 * Opens a specific Settings panel via the header gear Popover.
 */
export async function openSettingsPanel(page: Page, menuLabel: string): Promise<void> {
  await page.locator('button[title="Settings"]').click();
  await page.getByRole('button', { name: new RegExp(menuLabel.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) }).click();
}

/**
 * Authenticates directly against the REST API and returns the access token.
 */
export async function getApiToken(request: APIRequestContext): Promise<string> {
  const res = await request.post(`${E2E_CONFIG.apiUrl}/api/auth/login`, {
    data: {
      username: E2E_CONFIG.username,
      password: E2E_CONFIG.password,
    },
  });
  expect(res.ok()).toBeTruthy();
  const body = await res.json();
  return body.access_token;
}
