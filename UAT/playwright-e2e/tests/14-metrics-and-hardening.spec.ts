import { test, expect } from '@playwright/test';
import { E2E_CONFIG, getApiToken } from '../helpers/auth';

test.describe('Fase 1: Observability & Metrics', () => {
  test('GET /api/metrics returns Prometheus exposition and /api/metrics/json requires auth', async ({ request }) => {
    const promRes = await request.get(`${E2E_CONFIG.apiUrl}/api/metrics`);
    expect(promRes.status()).toBe(200);
    const body = await promRes.text();
    expect(body).toContain('cloud_radio_engine_playing');
    expect(body).toContain('cloud_radio_queue_length');

    const unauthRes = await request.get(`${E2E_CONFIG.apiUrl}/api/metrics/json`);
    expect(unauthRes.status()).toBe(401);

    const token = await getApiToken(request);
    const authRes = await request.get(`${E2E_CONFIG.apiUrl}/api/metrics/json`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(authRes.status()).toBe(200);
    const json = await authRes.json();
    expect(typeof json.queue_length).toBe('number');
  });
});
