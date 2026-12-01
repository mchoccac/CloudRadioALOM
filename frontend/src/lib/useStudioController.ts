'use client';

import { useEffect, useState, useCallback, useRef } from 'react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export interface StudioControllerConfig {
  hotkeys: Record<string, string>;
  midi: Record<string, string>;
  midi_enabled: boolean;
  hotkeys_enabled: boolean;
}

export type StudioActionHandler = (action: string) => void;

export function useStudioController(onAction: StudioActionHandler) {
  const [config, setConfig] = useState<StudioControllerConfig>({
    hotkeys: { Space: 'play_pause', KeyN: 'next', KeyS: 'stop', KeyM: 'mic_toggle' },
    midi: {},
    midi_enabled: true,
    hotkeys_enabled: true,
  });
  const [midiSupported, setMidiSupported] = useState(false);
  const [midiInputs, setMidiInputs] = useState<string[]>([]);
  const onActionRef = useRef(onAction);
  onActionRef.current = onAction;

  const loadConfig = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/settings/controllers`);
      if (res.ok) {
        const data = await res.json();
        setConfig(data);
      }
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadConfig();
    const handler = () => loadConfig();
    window.addEventListener('studio-controllers-updated', handler);
    return () => window.removeEventListener('studio-controllers-updated', handler);
  }, [loadConfig]);

  // Global keyboard hotkeys (skip active form inputs)
  useEffect(() => {
    if (!config.hotkeys_enabled) return;

    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return;
      }
      const action = config.hotkeys[e.code];
      if (action) {
        e.preventDefault();
        onActionRef.current(action);
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [config.hotkeys, config.hotkeys_enabled]);

  // Web MIDI API integration
  useEffect(() => {
    const nav = navigator as Navigator & {
      requestMIDIAccess?: () => Promise<any>;
    };
    if (typeof nav.requestMIDIAccess !== 'function') {
      setMidiSupported(false);
      return;
    }
    setMidiSupported(true);
    if (!config.midi_enabled) return;

    let midiAccess: any = null;
    let cancelled = false;

    const handleMidiMessage = (event: any) => {
      const data: Uint8Array = event.data;
      if (!data || data.length < 2) return;
      const status = data[0] & 0xf0;
      const d1 = data[1];
      const d2 = data.length > 2 ? data[2] : 0;

      let key: string | null = null;
      if (status === 0x90 && d2 > 0) {
        key = `note:${d1}`;
      } else if (status === 0xb0 && d2 >= 64) {
        key = `cc:${d1}`;
      }
      if (!key) return;

      // Broadcast for MIDI Learn UI
      window.dispatchEvent(new CustomEvent('studio-midi-learn', { detail: { key } }));

      const action = config.midi[key];
      if (action) {
        onActionRef.current(action);
      }
    };

    nav.requestMIDIAccess().then((access) => {
      if (cancelled) return;
      midiAccess = access;
      const names: string[] = [];
      access.inputs.forEach((input: any) => {
        names.push(input.name || 'MIDI Device');
        input.onmidimessage = handleMidiMessage;
      });
      setMidiInputs(names);
    }).catch(() => {
      setMidiSupported(false);
    });

    return () => {
      cancelled = true;
      if (midiAccess?.inputs) {
        midiAccess.inputs.forEach((input: any) => {
          input.onmidimessage = null;
        });
      }
    };
  }, [config.midi, config.midi_enabled]);

  return { config, midiSupported, midiInputs, reload: loadConfig };
}
