'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

interface WebRTCConfig {
  enabled: boolean;
  ice_servers: RTCIceServer[];
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export function useWebRTCMic() {
  const [config, setConfig] = useState<WebRTCConfig | null>(null);
  const pcRef = useRef<RTCPeerConnection | null>(null);
  const peerIdRef = useRef<string | null>(null);
  const webrtcUnavailableUntilRef = useRef<number>(0);

  useEffect(() => {
    let cancelled = false;
    const loadConfig = async () => {
      try {
        const res = await fetch(`${API_BASE}/api/webrtc/config`);
        if (res.ok && !cancelled) {
          const data: WebRTCConfig = await res.json();
          setConfig(data);
        }
      } catch {
        if (!cancelled) {
          setConfig({ enabled: false, ice_servers: [] });
        }
      }
    };
    loadConfig();
    return () => {
      cancelled = true;
    };
  }, []);

  const isWebRTCSupported = useCallback((): boolean => {
    if (typeof window === 'undefined') return false;
    if (!window.isSecureContext) return false;
    if (typeof RTCPeerConnection === 'undefined') return false;
    if (config && !config.enabled) return false;
    return true;
  }, [config]);

  const stopWebRTCMic = useCallback(async () => {
    const pid = peerIdRef.current;
    peerIdRef.current = null;

    if (pcRef.current) {
      try {
        pcRef.current.close();
      } catch {
        // ignore close errors
      }
      pcRef.current = null;
    }

    if (pid) {
      try {
        await fetch(`${API_BASE}/api/webrtc/mic/${pid}`, { method: 'DELETE' });
      } catch {
        // best-effort cleanup
      }
    }
  }, []);

  const startWebRTCMic = useCallback(
    async (stream: MediaStream, stationId = 1): Promise<boolean> => {
      if (!isWebRTCSupported()) {
        return false;
      }
      if (Date.now() < webrtcUnavailableUntilRef.current) {
        return false;
      }

      await stopWebRTCMic();

      let pc: RTCPeerConnection | null = null;
      try {
        const iceServers = config?.ice_servers ?? [];
        pc = new RTCPeerConnection({ iceServers });
        pcRef.current = pc;

        stream.getAudioTracks().forEach((track) => {
          pc!.addTrack(track, stream);
        });

        const offer = await pc.createOffer({
          offerToReceiveAudio: false,
          offerToReceiveVideo: false,
        });
        await pc.setLocalDescription(offer);

        // Fast ICE gathering: resolve 150ms after first candidate or max 400ms total
        await new Promise<void>((resolve) => {
          if (!pc || pc.iceGatheringState === 'complete') {
            resolve();
            return;
          }
          let settled = false;
          let candidateGraceTimer: ReturnType<typeof setTimeout> | null = null;
          const finish = () => {
            if (settled) return;
            settled = true;
            clearTimeout(hardCapTimer);
            if (candidateGraceTimer) clearTimeout(candidateGraceTimer);
            pc?.removeEventListener('icegatheringstatechange', onStateChange);
            pc?.removeEventListener('icecandidate', onCandidate);
            resolve();
          };
          const hardCapTimer = setTimeout(finish, 400);
          const onStateChange = () => {
            if (pc?.iceGatheringState === 'complete') {
              finish();
            }
          };
          const onCandidate = (ev: RTCPeerConnectionIceEvent) => {
            if (ev.candidate && !candidateGraceTimer) {
              candidateGraceTimer = setTimeout(finish, 150);
            } else if (!ev.candidate) {
              finish();
            }
          };
          pc.addEventListener('icegatheringstatechange', onStateChange);
          pc.addEventListener('icecandidate', onCandidate);
        });

        const localDesc = pc.localDescription;
        if (!localDesc) {
          throw new Error('Missing local SDP description');
        }

        const res = await fetch(`${API_BASE}/api/webrtc/mic/offer`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            sdp: localDesc.sdp,
            type: localDesc.type,
            station_id: stationId,
          }),
        });

        if (!res.ok) {
          throw new Error(`WebRTC offer rejected (${res.status})`);
        }

        const answer: { peer_id: string; sdp: string; type: RTCSdpType } = await res.json();
        peerIdRef.current = answer.peer_id;

        await pc.setRemoteDescription(
          new RTCSessionDescription({ sdp: answer.sdp, type: answer.type })
        );

        // Verify ICE / PeerConnection connects within 1.2s, otherwise cache fallback & use /ws/mic
        const connected = await new Promise<boolean>((resolve) => {
          if (
            pc!.connectionState === 'connected' ||
            pc!.iceConnectionState === 'connected' ||
            pc!.iceConnectionState === 'completed'
          ) {
            resolve(true);
            return;
          }
          const timer = setTimeout(() => {
            cleanupListeners();
            resolve(false);
          }, 1200);

          const onConnChange = () => {
            const cState = pc?.connectionState;
            const iState = pc?.iceConnectionState;
            if (cState === 'connected' || iState === 'connected' || iState === 'completed') {
              clearTimeout(timer);
              cleanupListeners();
              resolve(true);
            } else if (cState === 'failed' || iState === 'failed') {
              clearTimeout(timer);
              cleanupListeners();
              resolve(false);
            }
          };

          const cleanupListeners = () => {
            pc?.removeEventListener('connectionstatechange', onConnChange);
            pc?.removeEventListener('iceconnectionstatechange', onConnChange);
          };

          pc!.addEventListener('connectionstatechange', onConnChange);
          pc!.addEventListener('iceconnectionstatechange', onConnChange);
        });

        if (!connected) {
          webrtcUnavailableUntilRef.current = Date.now() + 5 * 60_000;
          await stopWebRTCMic();
          return false;
        }

        return true;
      } catch (err) {
        console.warn('WebRTC mic negotiation failed, falling back to /ws/mic:', err);
        webrtcUnavailableUntilRef.current = Date.now() + 5 * 60_000;
        await stopWebRTCMic();
        return false;
      }
    },
    [config, isWebRTCSupported, stopWebRTCMic]
  );

  return {
    webrtcConfig: config,
    isWebRTCSupported,
    startWebRTCMic,
    stopWebRTCMic,
  };
}
