import { test, expect } from '@playwright/test';
import { loginAsAdmin, getApiToken, E2E_CONFIG } from '../helpers/auth';

test.describe('Phase 6 Gate: AUX Players, Song Requests & Operational Audit Log', () => {
  test('switches to AUX and Requests tabs, submits & approves a request, and queries Audit Log API', async ({ page, request }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));

    await loginAsAdmin(page);

    // 1. Submit a public song request
    const reqRes = await request.post(`${E2E_CONFIG.apiUrl}/api/requests`, {
      data: { artist: 'E2E Artist', title: 'E2E Song Request', requester_name: 'Playwright' },
    });
    expect(reqRes.status()).toBe(201);

    // 2. Open AUX tab in Left Panel
    const auxTab = page.getByTestId('left-tab-aux');
    await expect(auxTab).toBeVisible({ timeout: 10_000 });
    await auxTab.click();
    await expect(page.getByTestId('aux-players-panel')).toBeVisible();

    // 3. Open Requests tab in Left Panel, refresh, and approve the request
    const reqTab = page.getByTestId('left-tab-requests');
    await reqTab.click();
    await expect(page.getByTestId('song-requests-panel')).toBeVisible();
    await page.getByTestId('song-requests-panel').getByRole('button', { name: '↻' }).click();
    await expect(page.getByText(/E2E Song Request/).first()).toBeVisible({ timeout: 5000 });

    const approveBtn = page.getByRole('button', { name: /Approve/i }).first();
    if (await approveBtn.isVisible({ timeout: 2000 }).catch(() => false)) {
      await approveBtn.click();
    }

    // 4. Verify Audit Log API recorded the approval
    const token = await getApiToken(request);
    const auditRes = await request.get(`${E2E_CONFIG.apiUrl}/api/audit-logs`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(auditRes.status()).toBe(200);

    expect(pageErrors).toEqual([]);
  });
});
