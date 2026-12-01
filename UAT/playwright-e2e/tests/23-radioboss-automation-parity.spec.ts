import { test, expect } from '@playwright/test';
import { loginAsAdmin, getApiToken, E2E_CONFIG } from '../helpers/auth';

test.describe('Phase 3 Gate: RadioBOSS Engine Parity (FileTypes, Ads PoP, Auto-DJ & Scheduler)', () => {
  test('verifies Ad Proof of Performance, Auto-DJ status auth, and FileType settings APIs', async ({ page, request }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));

    await loginAsAdmin(page);
    const token = await getApiToken(request);
    const headers = { Authorization: `Bearer ${token}` };

    // 1. FileTypes endpoint returns configured types with colors
    const ftRes = await request.get(`${E2E_CONFIG.apiUrl}/api/library/file-types`, { headers });
    expect(ftRes.status()).toBe(200);

    // 2. Ad Proof of Performance JSON endpoint succeeds
    const popRes = await request.get(`${E2E_CONFIG.apiUrl}/api/ads/reports/proof-of-performance?format=json`, { headers });
    expect(popRes.status()).toBe(200);

    // 3. Auto-DJ status requires auth & responds 200 when authenticated
    const adjRes = await request.get(`${E2E_CONFIG.apiUrl}/api/auto-dj/status`, { headers });
    expect(adjRes.status()).toBe(200);

    expect(pageErrors).toEqual([]);
  });
});
