import { test, expect } from '@playwright/test';
import { loginAsAdmin } from '../helpers/auth';

test.describe('Phase 5: WebRTC Microphone & Automatic /ws/mic Fallback', () => {
  test('falls back transparently to WS • PCM when WebRTC offer fails or non-secure context', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));

    // Mock getUserMedia with a synthetic silent MediaStream so headless Chromium can open the mic
    await page.addInitScript(() => {
      const fakeStreamFn = async () => {
        const ctx = new AudioContext();
        const dest = ctx.createMediaStreamDestination();
        return dest.stream;
      };
      if (!navigator.mediaDevices) {
        Object.defineProperty(navigator, 'mediaDevices', {
          value: { getUserMedia: fakeStreamFn },
          configurable: true,
        });
      } else {
        navigator.mediaDevices.getUserMedia = fakeStreamFn;
      }
    });

    // Force WebRTC offer to fail (simulates strict NAT / disabled / HTTP fallback)
    await page.route('**/api/webrtc/mic/offer', async (route) => {
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'WebRTC disabled for fallback test' }),
      });
    });

    await loginAsAdmin(page);

    const micBtn = page.getByTitle(/Click to activate MIC|Clic para activar MIC/i);
    await expect(micBtn).toBeVisible({ timeout: 10_000 });
    await micBtn.click();

    // Must fall back transparently to WS • PCM without errors
    const badge = page.getByTestId('mic-transport-badge');
    await expect(badge).toBeVisible({ timeout: 8_000 });
    await expect(badge).toContainText('WS • PCM');

    // Toggle mic off cleanly
    const micOffBtn = page.getByTitle(/Click to deactivate MIC|Clic para desactivar MIC/i);
    await micOffBtn.click();
    await expect(badge).toBeHidden({ timeout: 5_000 });

    expect(pageErrors).toEqual([]);
  });

  test('displays WebRTC • Opus badge when WebRTC negotiation succeeds', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));

    // Mock SecureContext + RTCPeerConnection + getUserMedia so WebRTC path succeeds in http://localhost E2E
    await page.addInitScript(() => {
      Object.defineProperty(window, 'isSecureContext', { value: true, configurable: true });
      const fakeStreamFn = async () => {
        const ctx = new AudioContext();
        const dest = ctx.createMediaStreamDestination();
        return dest.stream;
      };
      if (!navigator.mediaDevices) {
        Object.defineProperty(navigator, 'mediaDevices', {
          value: { getUserMedia: fakeStreamFn },
          configurable: true,
        });
      } else {
        navigator.mediaDevices.getUserMedia = fakeStreamFn;
      }

      class MockRTCPeerConnection extends EventTarget {
        iceGatheringState = 'complete';
        connectionState = 'connected';
        iceConnectionState = 'connected';
        localDescription = { sdp: 'v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\n', type: 'offer' };
        addTrack() {}
        async createOffer() {
          return this.localDescription;
        }
        async setLocalDescription(desc: unknown) {
          this.localDescription = desc as { sdp: string; type: string };
        }
        async setRemoteDescription() {}
        close() {
          this.connectionState = 'closed';
        }
      }
      (window as unknown as { RTCPeerConnection: unknown }).RTCPeerConnection = MockRTCPeerConnection;
    });

    await page.route('**/api/webrtc/config', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ enabled: true, ice_servers: [] }),
      });
    });
    await page.route('**/api/webrtc/mic/offer', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ peer_id: 'mock-peer-1', sdp: 'v=0\r\n', type: 'answer' }),
      });
    });
    await page.route('**/api/webrtc/mic/mock-peer-1', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ status: 'ok', closed: true, peer_id: 'mock-peer-1' }),
      });
    });

    await loginAsAdmin(page);

    const micBtn = page.getByTitle(/Click to activate MIC|Clic para activar MIC/i);
    await expect(micBtn).toBeVisible({ timeout: 10_000 });
    await micBtn.click();

    const badge = page.getByTestId('mic-transport-badge');
    await expect(badge).toBeVisible({ timeout: 8_000 });
    await expect(badge).toContainText('WebRTC • Opus');

    const micOffBtn = page.getByTitle(/Click to deactivate MIC|Clic para desactivar MIC/i);
    await micOffBtn.click();
    await expect(badge).toBeHidden({ timeout: 5_000 });

    expect(pageErrors).toEqual([]);
  });
});
