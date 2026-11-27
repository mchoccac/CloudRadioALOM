import { test, expect } from '@playwright/test';
import { E2E_CONFIG, getApiToken, loginAsAdmin } from '../helpers/auth';

test.describe('Scheduler Events', () => {
  test('should list, create, update, and delete a scheduler event', async ({ page, request }) => {
    await loginAsAdmin(page);
    const token = await getApiToken(request);
    const authHeaders = { Authorization: `Bearer ${token}` };

    const listRes = await request.get(`${E2E_CONFIG.apiUrl}/api/scheduler`, { headers: authHeaders });
    expect(listRes.status()).toBe(200);

    const eventName = `E2E_Event_${Date.now()}`;
    const createRes = await request.post(`${E2E_CONFIG.apiUrl}/api/scheduler`, {
      headers: authHeaders,
      data: {
        name: eventName,
        action: 'say_time_temp',
        filename: '',
        hour: 23,
        minute: 59,
        second: 0,
        days_of_week: '1111100',
        enabled: true,
      },
    });
    expect(createRes.ok()).toBeTruthy();
    const created = await createRes.json();

    try {
      const afterCreateRes = await request.get(`${E2E_CONFIG.apiUrl}/api/scheduler`, { headers: authHeaders });
      expect(afterCreateRes.ok()).toBeTruthy();
      const afterCreateJson = await afterCreateRes.json();
      const found = (afterCreateJson.events || []).some((e: { id: string }) => e.id === created.id);
      expect(found).toBeTruthy();

      await page.reload();
      await expect(page.getByText(eventName)).toBeAttached({ timeout: 10_000 });

      const updateRes = await request.put(`${E2E_CONFIG.apiUrl}/api/scheduler/${created.id}`, {
        headers: authHeaders,
        data: { name: `${eventName}_Updated`, enabled: false },
      });
      expect(updateRes.ok()).toBeTruthy();
    } finally {
      const delRes = await request.delete(`${E2E_CONFIG.apiUrl}/api/scheduler/${created.id}`, {
        headers: authHeaders,
      });
      expect(delRes.ok()).toBeTruthy();
    }
  });
});
