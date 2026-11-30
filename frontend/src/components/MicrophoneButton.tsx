'use client';

import { useState, useCallback, useRef, useEffect } from 'react';
import { useAuth } from '../lib/AuthContext';
import { useI18n } from '../lib/I18nContext';
import { useWebRTCMic } from '../hooks/useWebRTCMic';

import type { WsMessage } from '../lib/types';

interface Props {
  send: (msg: WsMessage) => void;
}

/**
 * MicrophoneButton - Toggle ON/OFF for browser microphone.
 *
 * When activated:
 * 1. Sends mic_on command via the status WebSocket
 * 2. Opens a dedicated WebSocket connection to /ws/mic
 * 3. Captures audio from browser mic via getUserMedia
 * 4. Sends raw PCM 16-bit mono 44100Hz chunks to the server
 *
 * When deactivated:
 * 1. Stops getUserMedia
 * 2. Closes the mic WebSocket
 * 3. Sends mic_off command via the status WebSocket
 */
export function MicrophoneButton({ send }: Props) {
  const { hasPermission, authenticated } = useAuth();
  const { dict } = useI18n();
  const { startWebRTCMic, stopWebRTCMic } = useWebRTCMic();
  const [active, setActive] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [transportMode, setTransportMode] = useState<'webrtc' | 'ws' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pttCancelledRef = useRef(false);
  const micWsRef = useRef<WebSocket | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const processorUrlRef = useRef<string | null>(null);
  
  const [pushToTalk, setPushToTalk] = useState(false);
  const [micModuleEnabled, setMicModuleEnabled] = useState(true);

  // Check if user has permission to use mic
  const canUseMic = !authenticated || hasPermission('use_mic');

  // Fetch settings to determine push-to-talk and master mic enabled state
  useEffect(() => {
    const fetchSettings = async () => {
      try {
        const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
        const res = await fetch(`${apiBase}/api/settings/mic`);
        if (res.ok) {
          const data = await res.json();
          setPushToTalk(Boolean(data.push_to_talk));
          setMicModuleEnabled(data.enabled !== false);
        }
      } catch (err) {
        console.error('Failed to fetch mic settings:', err);
      }
    };
    fetchSettings();
    const onMicEnabledChanged = (e: Event) => {
      const enabled = Boolean((e as CustomEvent).detail);
      setMicModuleEnabled(enabled);
    };
    window.addEventListener('alom-mic-enabled-changed', onMicEnabledChanged);
    return () => window.removeEventListener('alom-mic-enabled-changed', onMicEnabledChanged);
  }, []);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      stopMicCapture();
    };
  }, []);

  const stopMicCapture = useCallback(() => {
    // Stop audio worklet / processor
    if (workletNodeRef.current) {
      workletNodeRef.current.disconnect();
      workletNodeRef.current = null;
    }
    if (processorUrlRef.current) {
      URL.revokeObjectURL(processorUrlRef.current);
      processorUrlRef.current = null;
    }
    if (processorRef.current) {
      processorRef.current.disconnect();
      processorRef.current = null;
    }

    // Close audio context
    if (audioContextRef.current) {
      audioContextRef.current.close().catch(() => {});
      audioContextRef.current = null;
    }

    // Stop media stream tracks
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach(track => track.stop());
      mediaStreamRef.current = null;
    }

    // Close mic WebSocket
    if (micWsRef.current) {
      micWsRef.current.close();
      micWsRef.current = null;
    }

    // Close WebRTC peer session if active
    stopWebRTCMic().catch(() => {});
    setTransportMode(null);
  }, [stopWebRTCMic]);

  const startMicCapture = useCallback(async () => {
    if (connecting) return;
    pttCancelledRef.current = false;
    setConnecting(true);
    setError(null);
    try {
      // Get user media (mic) first so both WebRTC and WS can share the same capture
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 44100,
          sampleSize: 16,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        }
      });
      mediaStreamRef.current = stream;

      // 1. Try ultra-low-latency WebRTC transport first
      const stationId = parseInt(localStorage.getItem('alom_station_id') || '1', 10) || 1;
      const webrtcOk = await startWebRTCMic(stream, stationId);
      if (pttCancelledRef.current) {
        stopMicCapture();
        return;
      }
      if (webrtcOk) {
        send({ action: 'mic_on' });
        setTransportMode('webrtc');
        setActive(true);
        setError(null);
        return;
      }

      // 2. Transparent fallback to /ws/mic (PCM S16LE)
      const token = localStorage.getItem('alom_access_token');
      const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
      const WS_BASE = API_BASE.replace(/^http/, 'ws');
      const micWsUrl = token
        ? `${WS_BASE}/ws/mic?token=${token}&station_id=${stationId}`
        : `${WS_BASE}/ws/mic?station_id=${stationId}`;

      // Open dedicated WebSocket for mic audio
      const micWs = new WebSocket(micWsUrl);
      micWsRef.current = micWs;

      // Wait for WebSocket to open
      await new Promise<void>((resolve, reject) => {
        micWs.onopen = () => resolve();
        micWs.onerror = () => reject(new Error('Failed to connect mic WebSocket'));
        // Timeout after 5 seconds
        setTimeout(() => reject(new Error('Mic WebSocket connection timeout')), 5000);
      });

      // Activate mic on server before streaming PCM so initial words are not dropped
      send({ action: 'mic_on' });

      // Create low-latency audio context for capture
      const audioContext = new AudioContext({
        sampleRate: 44100,
        latencyHint: 'interactive',
      });
      audioContextRef.current = audioContext;

      // Create source from mic stream
      const source = audioContext.createMediaStreamSource(stream);

      const sendFloatChunk = (inputData: Float32Array) => {
        const pcmData = new Int16Array(inputData.length);
        for (let i = 0; i < inputData.length; i++) {
          const sample = Math.max(-1, Math.min(1, inputData[i]));
          pcmData[i] = sample < 0 ? sample * 0x8000 : sample * 0x7FFF;
        }
        if (micWsRef.current?.readyState === WebSocket.OPEN) {
          micWsRef.current.send(pcmData.buffer);
        }
      };

      // Prefer AudioWorklet (512 samples ~ 11.6ms) with ScriptProcessor(1024) fallback
      try {
        const workletCode = `
          class MicCaptureProcessor extends AudioWorkletProcessor {
            constructor() {
              super();
              this._buf = new Float32Array(512);
              this._offset = 0;
            }
            process(inputs) {
              const input = inputs[0]?.[0];
              if (!input) return true;
              let idx = 0;
              while (idx < input.length) {
                const space = 512 - this._offset;
                const copy = Math.min(space, input.length - idx);
                this._buf.set(input.subarray(idx, idx + copy), this._offset);
                this._offset += copy;
                idx += copy;
                if (this._offset >= 512) {
                  this.port.postMessage(this._buf.slice(0));
                  this._offset = 0;
                }
              }
              return true;
            }
          }
          registerProcessor('mic-capture-processor', MicCaptureProcessor);
        `;
        const blobUrl = URL.createObjectURL(new Blob([workletCode], { type: 'application/javascript' }));
        processorUrlRef.current = blobUrl;
        await audioContext.audioWorklet.addModule(blobUrl);
        const workletNode = new AudioWorkletNode(audioContext, 'mic-capture-processor');
        workletNode.port.onmessage = (e) => {
          if (e.data instanceof Float32Array) {
            sendFloatChunk(e.data);
          }
        };
        source.connect(workletNode);
        workletNode.connect(audioContext.destination);
        workletNodeRef.current = workletNode;
      } catch {
        const processor = audioContext.createScriptProcessor(1024, 1, 1);
        processorRef.current = processor;
        processor.onaudioprocess = (event) => {
          sendFloatChunk(event.inputBuffer.getChannelData(0));
        };
        source.connect(processor);
        processor.connect(audioContext.destination);
      }

      setTransportMode('ws');
      setActive(true);
      setError(null);

    } catch (err) {
      console.error('Failed to start mic capture:', err);
      setError(err instanceof Error ? err.message : 'Failed to access microphone');
      stopMicCapture();
      setActive(false);
    } finally {
      setConnecting(false);
    }
  }, [connecting, send, startWebRTCMic, stopMicCapture]);

  const handleToggle = useCallback(() => {
    if (active) {
      // Deactivate mic
      stopMicCapture();
      setActive(false);
      setError(null);
      send({ action: 'mic_off' });
    } else {
      // Activate mic
      startMicCapture();
    }
  }, [active, send, startMicCapture, stopMicCapture]);

  // If user is authenticated but doesn't have use_mic permission, hide the button
  if (authenticated && !canUseMic) {
    return null;
  }

  return (
    <div className="flex items-center gap-2">
      {/* Toggle switch container */}
      <button
        disabled={connecting || !micModuleEnabled}
        onClick={pushToTalk ? undefined : handleToggle}
        onMouseDown={pushToTalk ? () => { if (!active && !connecting && micModuleEnabled) startMicCapture(); } : undefined}
        onMouseUp={pushToTalk ? () => { pttCancelledRef.current = true; if (active) { stopMicCapture(); setActive(false); setError(null); send({ action: 'mic_off' }); } } : undefined}
        onMouseLeave={pushToTalk ? () => { pttCancelledRef.current = true; if (active) { stopMicCapture(); setActive(false); setError(null); send({ action: 'mic_off' }); } } : undefined}
        className={`
          relative flex items-center gap-2 px-4 py-2 rounded-lg font-bold text-sm
          select-none transition-all duration-200
          ${
            !micModuleEnabled
              ? 'bg-studio-surface-2/50 text-studio-text-dim/40 border border-studio-border/50 cursor-not-allowed'
              : active
              ? 'bg-studio-danger text-white shadow-lg shadow-studio-danger/40'
              : connecting
                ? 'bg-studio-surface-3 text-studio-accent border border-studio-accent/50 cursor-wait animate-pulse'
                : 'bg-studio-surface-2 text-studio-text-dim border border-studio-border hover:bg-studio-surface-3 hover:text-studio-text'
          }
        `}
        title={
          connecting
            ? dict.nowPlaying.connecting
            : active
              ? dict.nowPlaying.micDeactivateTitle
              : dict.nowPlaying.micActivateTitle
        }
      >
        {/* Mic icon */}
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill={active ? 'currentColor' : 'none'}
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" />
          <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
          <line x1="12" y1="19" x2="12" y2="23" />
          <line x1="8" y1="23" x2="16" y2="23" />
        </svg>

        <span>{connecting ? dict.nowPlaying.connecting : active ? dict.nowPlaying.micOnAir : dict.nowPlaying.mic}</span>

        {/* Toggle slider indicator */}
        <span
          className={`
            ml-1 w-5 h-5 rounded-full flex items-center justify-center text-[10px]
            transition-all duration-200
            ${active ? 'bg-white text-studio-danger' : 'bg-studio-surface-1 text-studio-text-dim'}
          `}
        >
          {active ? '●' : '○'}
        </span>
      </button>

      {/* ON AIR label + Transport badge */}
      {active && (
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] font-bold text-studio-danger uppercase tracking-widest animate-pulse">
            🔴 ON AIR
          </span>
          {transportMode && (
            <span
              data-testid="mic-transport-badge"
              title={
                transportMode === 'webrtc'
                  ? dict.nowPlaying.micWebRtcTitle
                  : dict.nowPlaying.micWsTitle
              }
              className={`px-1.5 py-0.5 rounded text-[10px] font-semibold tracking-tight ${
                transportMode === 'webrtc'
                  ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                  : 'bg-amber-500/20 text-amber-300 border border-amber-500/30'
              }`}
            >
              {transportMode === 'webrtc'
                ? dict.nowPlaying.micWebRtcBadge
                : dict.nowPlaying.micWsBadge}
            </span>
          )}
        </div>
      )}

      {/* Error message */}
      {error && (
        <span className="text-[10px] text-studio-danger max-w-[200px] truncate" title={error}>
          ⚠️ {error}
        </span>
      )}
    </div>
  );
}
