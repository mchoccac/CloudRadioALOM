'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import type { StudioControllerConfig } from '../../lib/useStudioController';
import { useI18n } from '../../lib/I18nContext';
import { SettingsSyncBar } from './SettingsSyncBar';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const STUDIO_ACTIONS = [
  { id: 'play_pause', label: 'Play / Pause' },
  { id: 'next', label: 'Next Track' },
  { id: 'stop', label: 'Stop' },
  { id: 'mic_toggle', label: 'Microphone Toggle' },
  { id: 'cart_1', label: 'Cart Wall Slot 1' },
  { id: 'cart_2', label: 'Cart Wall Slot 2' },
  { id: 'cart_3', label: 'Cart Wall Slot 3' },
  { id: 'cart_4', label: 'Cart Wall Slot 4' },
];

export function ControllerSettingsPanel({ onClose }: { onClose?: () => void }) {
  const { dict } = useI18n();
  const [config, setConfig] = useState<StudioControllerConfig>({
    hotkeys: { Space: 'play_pause', KeyN: 'next', KeyS: 'stop', KeyM: 'mic_toggle' },
    midi: {},
    midi_enabled: true,
    hotkeys_enabled: true,
  });
  const [learningAction, setLearningAction] = useState<string | null>(null);
  const [midiSupported, setMidiSupported] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const loadedRef = useRef(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const nav = navigator as Navigator & { requestMIDIAccess?: unknown };
    setMidiSupported(typeof nav.requestMIDIAccess === 'function');
    fetch(`${API_BASE}/api/settings/controllers`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setConfig(d);
      })
      .catch(() => {})
      .finally(() => {
        loadedRef.current = true;
      });
  }, []);

  useEffect(() => {
    if (!learningAction) return;
    const onMidi = (e: Event) => {
      const key = (e as CustomEvent<{ key: string }>).detail?.key;
      if (!key) return;
      setConfig((prev) => {
        const nextMidi = { ...prev.midi };
        Object.keys(nextMidi).forEach((k) => {
          if (nextMidi[k] === learningAction) delete nextMidi[k];
        });
        nextMidi[key] = learningAction;
        return { ...prev, midi: nextMidi };
      });
      setLearningAction(null);
    };
    window.addEventListener('studio-midi-learn', onMidi);
    return () => window.removeEventListener('studio-midi-learn', onMidi);
  }, [learningAction]);

  const getKeyForAction = (map: Record<string, string>, action: string) =>
    Object.keys(map).find((k) => map[k] === action) || '';

  const setHotkey = (action: string, code: string) => {
    setConfig((prev) => {
      const next = { ...prev.hotkeys };
      Object.keys(next).forEach((k) => {
        if (next[k] === action) delete next[k];
      });
      if (code.trim()) next[code.trim()] = action;
      return { ...prev, hotkeys: next };
    });
  };

  const persistControllers = useCallback(async (nextConfig: StudioControllerConfig) => {
    setSaving(true);
    setSaved(false);
    try {
      const res = await fetch(`${API_BASE}/api/settings/controllers`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(nextConfig),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      window.dispatchEvent(new CustomEvent('studio-controllers-updated'));
      setSaved(true);
      setTimeout(() => setSaved(false), 1800);
    } catch {
      // ignore transient errors
    } finally {
      setSaving(false);
    }
  }, []);

  useEffect(() => {
    if (!loadedRef.current) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      persistControllers(config);
    }, 300);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [config, persistControllers]);

  const handleRestoreDefaults = useCallback(async () => {
    const defaults: StudioControllerConfig = {
      hotkeys: { Space: 'play_pause', KeyN: 'next', KeyS: 'stop', KeyM: 'mic_toggle' },
      midi: {},
      midi_enabled: true,
      hotkeys_enabled: true,
    };
    setConfig(defaults);
    await persistControllers(defaults);
  }, [persistControllers]);

  return (
    <div className="p-4 space-y-4 text-xs">
      <div className="flex items-center justify-between bg-studio-surface-2/60 p-3 rounded border border-studio-border">
        <div>
          <div className="font-semibold text-studio-text">{dict.settingsControllers.title}</div>
          <div className="text-[11px] text-studio-text-dim">
            Web MIDI API: {midiSupported ? dict.settingsControllers.midiAvailable : dict.settingsControllers.midiUnavailable}
          </div>
        </div>
        <div className="flex gap-3">
          <label className="flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={config.hotkeys_enabled}
              onChange={(e) => setConfig({ ...config, hotkeys_enabled: e.target.checked })}
            />
            {dict.settingsControllers.hotkeys}
          </label>
          <label className="flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={config.midi_enabled}
              onChange={(e) => setConfig({ ...config, midi_enabled: e.target.checked })}
            />
            {dict.settingsControllers.midi}
          </label>
        </div>
      </div>

      <div className="space-y-2">
        {STUDIO_ACTIONS.map((act) => {
          const hotkey = getKeyForAction(config.hotkeys, act.id);
          const midiKey = getKeyForAction(config.midi, act.id);
          const isLearning = learningAction === act.id;
          return (
            <div
              key={act.id}
              className="flex items-center gap-2 p-2 rounded bg-studio-surface-2/40 border border-studio-border/50"
            >
              <span className="flex-1 font-medium text-studio-text">
                {dict.settingsControllers.actions[act.id as keyof typeof dict.settingsControllers.actions] || act.label}
              </span>
              <input
                type="text"
                value={hotkey}
                placeholder={dict.settingsControllers.keyPlaceholder}
                onChange={(e) => setHotkey(act.id, e.target.value)}
                className="w-28 bg-studio-bg border border-studio-border rounded px-2 py-1 text-[11px] font-mono text-studio-text"
              />
              <button
                type="button"
                onClick={() => setLearningAction(isLearning ? null : act.id)}
                className={`px-2 py-1 rounded text-[11px] border ${
                  isLearning
                    ? 'bg-studio-warning/20 text-studio-warning border-studio-warning/40'
                    : 'bg-studio-surface border-studio-border text-studio-text-dim hover:text-studio-text'
                }`}
              >
                {isLearning ? dict.settingsControllers.listening : midiKey || dict.settingsControllers.midiLearn}
              </button>
            </div>
          );
        })}
      </div>

      <SettingsSyncBar
        saving={saving}
        saved={saved}
        onRestoreDefaults={handleRestoreDefaults}
      />
    </div>
  );
}
