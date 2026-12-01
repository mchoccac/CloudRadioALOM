import { test, expect } from '@playwright/test';
import { E2E_CONFIG } from '../helpers/auth';

test.describe('Security Regression Checks', () => {
  test('should block path traversal on /api/archive/download', async ({ request }) => {
    const res = await request.get(`${E2E_CONFIG.apiUrl}/api/archive/download/..%2F..%2Fetc%2Fpasswd`);
    expect([400, 401, 403, 404]).toContain(res.status());
    expect(res.status()).not.toBe(200);
  });

  test('should return 401 (not 500) on /api/auth/me without token', async ({ request }) => {
    const res = await request.get(`${E2E_CONFIG.apiUrl}/api/auth/me`);
    expect(res.status()).toBe(401);
  });

  test('should reject refresh_token when used as access_token on /api/auth/me', async ({ request }) => {
    const loginRes = await request.post(`${E2E_CONFIG.apiUrl}/api/auth/login`, {
      data: { username: E2E_CONFIG.username, password: E2E_CONFIG.password },
    });
    expect(loginRes.ok()).toBeTruthy();
    const { refresh_token } = await loginRes.json();

    const meRes = await request.get(`${E2E_CONFIG.apiUrl}/api/auth/me`, {
      headers: { Authorization: `Bearer ${refresh_token}` },
    });
    expect(meRes.status()).toBe(401);
  });

  test('should verify health endpoint returns healthy', async ({ request }) => {
    const res = await request.get(`${E2E_CONFIG.apiUrl}/api/health`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(['ok', 'healthy']).toContain(body.status);
  });

  test('should reject unauthenticated requests to protected REST endpoints with 401', async ({ request }) => {
    const protectedEndpoints = [
      '/api/queue',
      '/api/library/tracks',
      '/api/scheduler',
      '/api/settings/ui',
      '/api/rss',
    ];
    for (const ep of protectedEndpoints) {
      const res = await request.get(`${E2E_CONFIG.apiUrl}${ep}`);
      expect(res.status(), `${ep} should return 401`).toBe(401);
    }
  });
});
