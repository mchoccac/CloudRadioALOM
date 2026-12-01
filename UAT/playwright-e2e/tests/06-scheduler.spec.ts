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
      await expect(page.getByTestId('scheduler-drag-handle').first()).toBeVisible({ timeout: 10_000 });

      // Create a second recurring event and verify reorder persistence across reload
      const secondName = `E2E_Event_2_${Date.now()}`;
      const createRes2 = await request.post(`${E2E_CONFIG.apiUrl}/api/scheduler`, {
        headers: authHeaders,
        data: {
          name: secondName,
          action: 'say_time_temp',
          filename: '',
          hour: 23,
          minute: 58,
          second: 0,
          days_of_week: '1111100',
          enabled: true,
        },
      });
      expect(createRes2.ok()).toBeTruthy();
      const created2 = await createRes2.json();
      try {
        const reorderRes = await request.post(`${E2E_CONFIG.apiUrl}/api/scheduler/reorder`, {
          headers: authHeaders,
          data: { event_ids: [created2.id, created.id] },
        });
        expect(reorderRes.ok()).toBeTruthy();

        await page.reload();
        const afterReorder = await request.get(`${E2E_CONFIG.apiUrl}/api/scheduler`, { headers: authHeaders });
        const ids = (await afterReorder.json()).events.map((e: { id: string }) => e.id);
        expect(ids.indexOf(created2.id)).toBeLessThan(ids.indexOf(created.id));
      } finally {
        await request.delete(`${E2E_CONFIG.apiUrl}/api/scheduler/${created2.id}`, { headers: authHeaders });
      }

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
