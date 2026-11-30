/**
 * useAudioStream - Hook for receiving and playing PCM audio from the server
 * via WebSocket at /ws/audio.
 *
 * The server sends raw PCM 16-bit stereo 44100Hz audio chunks as binary messages.
 * This hook receives them and plays them via Web Audio API.
 *
 * Uses AudioWorklet when available (Chrome, Firefox), with fallback to
 * ScriptProcessorNode for browsers like Edge that may not support
 * AudioWorklet with Blob URLs.
 */

'use client';

import { useEffect, useRef, useState, useCallback } from 'react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const AUDIO_WS_URL = `${API_BASE.replace(/^http/, 'ws')}/ws/audio`;
const RECONNECT_DELAY = 2000;
const MAX_RECONNECT_DELAY = 30000;

interface AudioFormat {
  format: string;
  channels: number;
  sample_rate: number;
  sample_size: number;
}

interface UseAudioStreamReturn {
  connected: boolean;
  audioFormat: AudioFormat | null;
  resumeAudio: () => Promise<void>;
  setMainSinkId: (deviceId: string) => Promise<boolean>;
}

/**
 * AudioWorklet processor code as a Blob URL.
 * This processor receives PCM Float32 data via messages and outputs it.
 * NOTE: this.port (not this._port) is the built-in MessagePort in AudioWorkletProcessor.
 */
function createProcessorBlob(): string {
  const code = `
    class PCMPlayerProcessor extends AudioWorkletProcessor {
      constructor() {
        super();
        this._buffer = [];
        this._totalSamples = 0;
        this._maxSamples = 12288; // 6 stereo chunks (1024 frames * 2 ch) ~ 139ms
        this._trimTargetSamples = 6144; // ~70ms target after trim
        // IMPORTANT: 'this.port' is the built-in MessagePort (NOT this._port)
        this.port.onmessage = (event) => {
          const data = event.data;
          if (data instanceof Float32Array) {
            this._buffer.push(data);
            this._totalSamples += data.length;
            while (this._totalSamples > this._maxSamples && this._buffer.length > 1) {
              const dropped = this._buffer.shift();
              this._totalSamples -= dropped.length;
              if (this._totalSamples <= this._trimTargetSamples) break;
            }
          } else if (data === 'clear') {
            this._buffer = [];
            this._totalSamples = 0;
          }
        };
      }

      process(inputs, outputs, parameters) {
        const output = outputs[0];
        if (!output || output.length === 0) return true;

        const outputChannelCount = output.length;
        const frameCount = output[0].length;
        const SERVER_CHANNELS = 2; // Server always sends interleaved stereo

        if (this._buffer.length > 0) {
          const source = this._buffer[0];

          if (source.length >= frameCount * SERVER_CHANNELS) {
            for (let ch = 0; ch < outputChannelCount; ch++) {
              const outputChannel = output[ch];
              const sourceCh = ch < SERVER_CHANNELS ? ch : 0; // Map output channel to source channel
              for (let i = 0; i < frameCount; i++) {
                outputChannel[i] = source[i * SERVER_CHANNELS + sourceCh] || 0;
              }
            }
            const used = frameCount * SERVER_CHANNELS;
            if (used >= source.length) {
              this._buffer.shift();
              this._totalSamples -= source.length;
            } else {
              this._buffer[0] = source.slice(used);
              this._totalSamples -= used;
            }
          } else {
            for (let ch = 0; ch < outputChannelCount; ch++) {
              output[ch].fill(0);
            }
          }
        } else {
          for (let ch = 0; ch < outputChannelCount; ch++) {
            output[ch].fill(0);
          }
        }

        return true;
      }
    }

    registerProcessor('pcm-player-processor', PCMPlayerProcessor);
  `;
  return URL.createObjectURL(new Blob([code], { type: 'application/javascript' }));
}

export function useAudioStream(): UseAudioStreamReturn {
  const [connected, setConnected] = useState(false);
  const [audioFormat, setAudioFormat] = useState<AudioFormat | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const gainNodeRef = useRef<GainNode | null>(null);
  const scriptNodeRef = useRef<ScriptProcessorNode | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reconnectDelayRef = useRef(RECONNECT_DELAY);
  const mountedRef = useRef(true);
  const processorUrlRef = useRef<string | null>(null);
  const audioBufferRef = useRef<Float32Array[]>([]);
  const usingFallbackRef = useRef(false);

  // Resume AudioContext (must be called from user gesture handler)
  const resumeAudio = useCallback(async () => {
    const ctx = audioContextRef.current;
    if (!ctx) return;
    if (ctx.state === 'suspended') {
      try {
        await ctx.resume();
        console.log('[Audio] AudioContext resumed successfully');
      } catch (err) {
        console.warn('[Audio] Failed to resume AudioContext:', err);
      }
    }
  }, []);

  // Fallback: ScriptProcessorNode (works in all browsers)
  const initFallbackAudio = useCallback(() => {
    const audioCtx = audioContextRef.current;
    if (!audioCtx) return;

    try {
      // Create gain node
      const gainNode = audioCtx.createGain();
      gainNode.gain.value = 1.0;
      gainNode.connect(audioCtx.destination);
      gainNodeRef.current = gainNode;

      // Create ScriptProcessorNode (deprecated but universal)
      const bufferSize = 1024;
      const scriptNode = audioCtx.createScriptProcessor(bufferSize, 0, 2);
      scriptNode.onaudioprocess = (event) => {
        const output = event.outputBuffer;
        const outputChannelCount = output.numberOfChannels;
        const frameCount = output.length;
        const SERVER_CHANNELS = 2;

        const buf = audioBufferRef.current;
        if (buf.length > 0) {
          const source = buf[0];
          if (source.length >= frameCount * SERVER_CHANNELS) {
            for (let ch = 0; ch < outputChannelCount; ch++) {
              const outputData = output.getChannelData(ch);
              const sourceCh = ch < SERVER_CHANNELS ? ch : 0;
              for (let i = 0; i < frameCount; i++) {
                outputData[i] = source[i * SERVER_CHANNELS + sourceCh] || 0;
              }
            }
            const used = frameCount * SERVER_CHANNELS;
            if (used >= source.length) {
              buf.shift();
            } else {
              buf[0] = source.slice(used);
            }
          }
        }
      };
      scriptNode.connect(gainNode);
      scriptNodeRef.current = scriptNode;
      usingFallbackRef.current = true;

      console.log('[Audio] Using ScriptProcessorNode fallback');
    } catch (err) {
      console.error('[Audio] Fallback init failed:', err);
    }
  }, []);

  // Initialize AudioContext with AudioWorklet (preferred) or fallback
  const initAudio = useCallback(async () => {
    if (audioContextRef.current) return;

    try {
      const audioCtx = new (window.AudioContext || (window as any).webkitAudioContext)({
        sampleRate: 44100,
        latencyHint: 'interactive',
      });
      audioContextRef.current = audioCtx;

      // Try AudioWorklet first
      try {
        const blobUrl = createProcessorBlob();
        processorUrlRef.current = blobUrl;

        await audioCtx.audioWorklet.addModule(blobUrl);

        // Create gain node
        const gainNode = audioCtx.createGain();
        gainNode.gain.value = 1.0;
        gainNode.connect(audioCtx.destination);
        gainNodeRef.current = gainNode;

        // Create AudioWorkletNode
        const workletNode = new AudioWorkletNode(audioCtx, 'pcm-player-processor');
        workletNode.connect(gainNode);
        workletNodeRef.current = workletNode;
        usingFallbackRef.current = false;

        console.log('[Audio] AudioContext initialized with AudioWorklet, state:', audioCtx.state);
      } catch (workletErr) {
        console.warn('[Audio] AudioWorklet failed, using ScriptProcessorNode fallback:', workletErr);
        initFallbackAudio();
      }
    } catch (err) {
      console.error('[Audio] Failed to initialize AudioContext:', err);
    }
  }, [initFallbackAudio]);

  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return;
    const token = typeof window !== 'undefined' ? localStorage.getItem('alom_access_token') : null;
    if (!token) return;

    try {
      const stationId = typeof window !== 'undefined' ? (localStorage.getItem('alom_station_id') || '1') : '1';
      const ws = new WebSocket(`${AUDIO_WS_URL}?token=${encodeURIComponent(token)}&station_id=${stationId}`);
      ws.binaryType = 'arraybuffer';

      ws.onopen = () => {
        console.log('[Audio WS] Connected');
        setConnected(true);
        reconnectDelayRef.current = RECONNECT_DELAY;
        initAudio();
      };

      ws.onmessage = (event) => {
        if (typeof event.data === 'string') {
          // JSON message - audio format info or commands
          try {
            const msg = JSON.parse(event.data);
            if (msg.type === 'audio_format') {
              setAudioFormat({
                format: msg.format,
                channels: msg.channels,
                sample_rate: msg.sample_rate,
                sample_size: msg.sample_size,
              });
              console.log('[Audio WS] Format:', msg);
            } else if (msg.cmd === 'flush') {
              // Flush command: clear all audio buffers immediately
              console.log('[Audio WS] Flush command received - clearing buffers');
              audioBufferRef.current = [];
              if (workletNodeRef.current) {
                workletNodeRef.current.port.postMessage('clear');
              }
            }
          } catch {
            // Ignore parse errors
          }
        } else if (event.data instanceof ArrayBuffer) {
          // Binary PCM data - auto-resume AudioContext if suspended
          const ctx = audioContextRef.current;
          if (!ctx) return;
          if (ctx.state === 'suspended') {
            ctx.resume().catch(err => {
              console.warn('[Audio] Could not auto-resume AudioContext:', err);
            });
            return; // Do not accumulate buffered chunks while AudioContext is suspended
          }
          if (ctx.state !== 'running') return;

          const pcmData = new Int16Array(event.data);
          const floatData = new Float32Array(pcmData.length);

          // Convert Int16 to Float32
          for (let i = 0; i < pcmData.length; i++) {
            floatData[i] = pcmData[i] / 32768.0;
          }

          if (usingFallbackRef.current) {
            // ScriptProcessorNode fallback: push to shared buffer (bounded to ~139ms)
            audioBufferRef.current.push(floatData);
            if (audioBufferRef.current.length > 6) {
              audioBufferRef.current.splice(0, audioBufferRef.current.length - 3);
            }
          } else if (workletNodeRef.current) {
            // AudioWorklet: send via message port
            workletNodeRef.current.port.postMessage(floatData);
          }
        }
      };

      ws.onclose = () => {
        console.log('[Audio WS] Disconnected');
        setConnected(false);
        if (mountedRef.current) {
          const delay = reconnectDelayRef.current;
          reconnectDelayRef.current = Math.min(delay * 1.5, MAX_RECONNECT_DELAY);
          reconnectTimerRef.current = setTimeout(connect, delay);
        }
      };

      ws.onerror = () => {
        ws.close();
      };

      wsRef.current = ws;
    } catch (err) {
      console.error('[Audio WS] Connection error:', err);
      if (mountedRef.current) {
        reconnectTimerRef.current = setTimeout(connect, RECONNECT_DELAY);
      }
    }
  }, [initAudio]);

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

    return () => {
      mountedRef.current = false;
      window.removeEventListener('alom-auth-changed', handleAuthChanged);
      window.removeEventListener('alom-station-changed', handleAuthChanged);
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
      }
      // Cleanup audio context
      if (workletNodeRef.current) {
        workletNodeRef.current.disconnect();
        workletNodeRef.current = null;
      }
      if (scriptNodeRef.current) {
        scriptNodeRef.current.disconnect();
        scriptNodeRef.current = null;
      }
      if (gainNodeRef.current) {
        gainNodeRef.current.disconnect();
        gainNodeRef.current = null;
      }
      if (audioContextRef.current) {
        audioContextRef.current.close().catch(() => {});
        audioContextRef.current = null;
      }
      // Revoke blob URL
      if (processorUrlRef.current) {
        URL.revokeObjectURL(processorUrlRef.current);
        processorUrlRef.current = null;
      }
    };
  }, [connect]);

  const setMainSinkId = useCallback(async (deviceId: string): Promise<boolean> => {
    const ctx = audioContextRef.current as (AudioContext & { setSinkId?: (id: string) => Promise<void> }) | null;
    if (!ctx || typeof ctx.setSinkId !== 'function') {
      return false;
    }
    try {
      await ctx.setSinkId(deviceId === 'default' ? '' : deviceId);
      return true;
    } catch (err) {
      console.warn('[Audio] Failed to set main AudioContext sinkId:', err);
      return false;
    }
  }, []);

  useEffect(() => {
    const onSinkChanged = (e: Event) => {
      const devId = (e as CustomEvent<string>).detail || 'default';
      setMainSinkId(devId);
    };
    window.addEventListener('alom-main-sink-changed', onSinkChanged);
    return () => window.removeEventListener('alom-main-sink-changed', onSinkChanged);
  }, [setMainSinkId]);

  return {
    connected,
    audioFormat,
    resumeAudio,
    setMainSinkId,
  };
}

