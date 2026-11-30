/**
 * Custom hook for WebSocket connection to the radio engine.
 * Provides real-time status updates at 10Hz and control functions.
 */

'use client';

import { useEffect, useRef, useState, useCallback } from 'react';
import { TrackStatus, WsMessage } from './types';
import { radioStore, useRadioStructuralStatus } from './RadioStore';

// In development mode, NEXT_PUBLIC_* env vars are not available in the browser bundle.
// We use a hardcoded default that matches docker-compose configuration.
const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const WS_URL_BASE = `${API_BASE.replace(/^http/, 'ws')}/ws/status`;
const RECONNECT_DELAY = 2000;
const MAX_RECONNECT_DELAY = 30000;

interface UseRadioWebSocketReturn {
  status: TrackStatus;
  connected: boolean;
  send: (msg: WsMessage) => void;
  play: () => void;
  pause: () => void;
  stop: (fadeOutMs?: number) => void;
  next: (fadeOutMs?: number) => void;
  prev: () => void;
  setVolume: (volume: number) => void;
  addToQueue: (filename: string) => void;
  removeFromQueue: (index: number) => void;
  reorderQueue: (fromIndex: number, toIndex: number) => void;
  jumpToQueue: (index: number) => void;
  seek: (position: number) => void;
  cartPlay: (filename: string) => void;
  cartStop: () => void;
}

export function useRadioWebSocket(): UseRadioWebSocketReturn {
  const status = useRadioStructuralStatus();
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reconnectDelayRef = useRef(RECONNECT_DELAY);
  const mountedRef = useRef(true);

  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return;

    try {
      // Get JWT token & active station from localStorage if available
      const token = localStorage.getItem('alom_access_token');
      const stationId = localStorage.getItem('alom_station_id') || '1';
      const wsUrl = token
        ? `${WS_URL_BASE}?token=${token}&station_id=${stationId}`
        : `${WS_URL_BASE}?station_id=${stationId}`;
      const ws = new WebSocket(wsUrl);

      ws.onopen = () => {
        console.log('[WS] Connected to radio engine');
        setConnected(true);
        reconnectDelayRef.current = RECONNECT_DELAY;
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as TrackStatus;
          if (data && typeof data.timestamp === 'number') {
            // Ensure queue is always an array
            if (!Array.isArray(data.queue)) {
              data.queue = [];
            }
            radioStore.setStatus(data);
          }
        } catch {
          // Ignore non-JSON messages
        }
      };

      ws.onclose = () => {
        console.log('[WS] Disconnected');
        setConnected(false);
        if (mountedRef.current) {
          // Exponential backoff for reconnection
          const delay = reconnectDelayRef.current;
          reconnectDelayRef.current = Math.min(
            delay * 1.5,
            MAX_RECONNECT_DELAY
          );
          reconnectTimerRef.current = setTimeout(connect, delay);
        }
      };

      ws.onerror = () => {
        ws.close();
      };

      wsRef.current = ws;
    } catch (err) {
      console.error('[WS] Connection error:', err);
      if (mountedRef.current) {
        reconnectTimerRef.current = setTimeout(connect, RECONNECT_DELAY);
      }
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    connect();

    const handleAuthChanged = () => {
      if (wsRef.current) {
        wsRef.current.close();
      } else {
        connect();
      }
    };
    window.addEventListener('alom-auth-changed', handleAuthChanged);
    window.addEventListener('alom-station-changed', handleAuthChanged);

    const heartbeat = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ action: 'ping' }));
      }
    }, 25000);

    return () => {
      mountedRef.current = false;
      window.removeEventListener('alom-auth-changed', handleAuthChanged);
      window.removeEventListener('alom-station-changed', handleAuthChanged);
      clearInterval(heartbeat);
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [connect]);

  const send = useCallback((msg: WsMessage) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(msg));
    }
  }, []);

  const play = useCallback(() => send({ action: 'play' }), [send]);
  const pause = useCallback(() => send({ action: 'pause' }), [send]);
  const stop = useCallback((fadeOutMs?: number) => {
    send({ action: 'stop', fade_out_ms: fadeOutMs ?? 0 });
  }, [send]);
  const next = useCallback((fadeOutMs?: number) => {
    send({ action: 'next', fade_out_ms: fadeOutMs ?? 0 });
  }, [send]);
  const prev = useCallback(() => {
    send({ action: 'prev' });
  }, [send]);
  const setVolume = useCallback((volume: number) => {
    send({ action: 'set_volume', volume });
  }, [send]);
  const addToQueue = useCallback((filename: string) => {
    send({ action: 'add_to_queue', filename });
  }, [send]);
  const removeFromQueue = useCallback((index: number) => {
    send({ action: 'remove_from_queue', index });
  }, [send]);
  const reorderQueue = useCallback((fromIndex: number, toIndex: number) => {
    send({ action: 'reorder_queue', from_index: fromIndex, to_index: toIndex });
  }, [send]);
  const jumpToQueue = useCallback((index: number) => {
    send({ action: 'jump_to_queue', index });
  }, [send]);
  const seek = useCallback((position: number) => {
    send({ action: 'seek', position });
  }, [send]);
  const cartPlay = useCallback((filename: string) => {
    send({ action: 'cart_play', filename });
  }, [send]);
  const cartStop = useCallback(() => {
    send({ action: 'cart_stop' });
  }, [send]);

  return {
    status,
    connected,
    send,
    play,
    pause,
    stop,
    next,
    prev,
    setVolume,
    addToQueue,
    removeFromQueue,
    reorderQueue,
    jumpToQueue,
    seek,
    cartPlay,
    cartStop,
  };
}
