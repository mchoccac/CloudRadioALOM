'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { useToast } from '../../lib/ToastContext';
import { SettingsSyncBar } from './SettingsSyncBar';
import { useI18n } from '../../lib/I18nContext';
import { useSettings } from '../../lib/SettingsContext';
import { RequirePermission } from '../../lib/RequirePermission';

// Hardcoded API base for local dev matching other components
const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface MicrophoneSettings {
  enabled: boolean;
  ducking_level: number;
  mic_amplifier: number;
  push_to_talk: boolean;
  bed_enabled?: boolean;
  bed_filename?: string | null;
  bed_volume?: number;
  bed_fade_out_ms?: number;
}

// ─── UI Components ─────────────────────────────────────────────────────────

function SectionHeader({ title, description }: { title: string; description?: string }) {
  return (
    <div className="px-4 py-2 bg-studio-surface-2/50 border-y border-studio-border/50">
      <h3 className="text-[10px] font-bold text-studio-text-dim uppercase tracking-wider">{title}</h3>
      {description && (
        <p className="text-[9px] text-studio-text-dim/60 mt-0.5">{description}</p>
      )}
    </div>
  );
}

// ─── Main MicrophonePanel ──────────────────────────────────────────────

interface MicrophonePanelProps {
  onClose: () => void;
}

export function MicrophonePanel({ onClose }: MicrophonePanelProps) {
  const { toast } = useToast();
  const { dict, t } = useI18n();
  const { mainAudioDeviceId, setMainAudioDeviceId, pflAudioDeviceId, setPflAudioDeviceId } = useSettings();
  const [outputDevices, setOutputDevices] = useState<MediaDeviceInfo[]>([]);
  const [sinkIdSupported, setSinkIdSupported] = useState<boolean>(true);
  const [settings, setSettings] = useState<MicrophoneSettings>({
    enabled: true,
    ducking_level: 0.2,
    mic_amplifier: 1.0,
    push_to_talk: false,
    bed_enabled: false,
    bed_filename: '',
    bed_volume: 0.25,
    bed_fade_out_ms: 800,
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const debounceTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const settingsRef = useRef(settings);
  
  // Keep ref in sync with state
  useEffect(() => {
    settingsRef.current = settings;
  }, [settings]);

  // Fetch settings
  const fetchData = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/settings/mic`);
      if (res.ok) {
        const data = await res.json();
        setSettings(data);
      }
    } catch (err) {
      console.error('[Microphone] Failed to fetch settings:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
    const supported =
      typeof window !== 'undefined' &&
      (('setSinkId' in AudioContext.prototype) || ('setSinkId' in HTMLMediaElement.prototype));
    setSinkIdSupported(supported);
    if (typeof navigator !== 'undefined' && navigator.mediaDevices?.enumerateDevices) {
      navigator.mediaDevices
        .enumerateDevices()
        .then((devs) => setOutputDevices(devs.filter((d) => d.kind === 'audiooutput')))
        .catch(() => {});
    }
  }, [fetchData]);

  // Actually persist to backend
  const saveToBackend = useCallback(async (data: MicrophoneSettings) => {
    try {
      const res = await fetch(`${API_BASE}/api/settings/mic`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
      });

      if (!res.ok) throw new Error('Failed to save settings');
      
      const result = await res.json();
      setSettings(result);
      return true;
    } catch (err) {
      console.error('[Microphone] Failed to save settings:', err);
      return false;
    }
  }, []);

  // Auto-save with debounce - always reads latest settings from ref to avoid stale state
  const autoSave = useCallback((partial: Partial<MicrophoneSettings>, immediate = false) => {
    if (debounceTimer.current) clearTimeout(debounceTimer.current);
    
    const doSave = async () => {
      // Merge partial update with latest settings from ref (no stale state)
      const latest = settingsRef.current;
      const merged: MicrophoneSettings = { ...latest, ...partial };
      
      setSaving(true);
      const ok = await saveToBackend(merged);
      setSaving(false);
      if (ok) {
        setSaved(true);
        setTimeout(() => setSaved(false), 1500);
      }
    };

    if (immediate) {
      doSave();
    } else {
      debounceTimer.current = setTimeout(doSave, 300);
    }
  }, [saveToBackend]);

  // Restore default settings and persist immediately
  const resetToDefault = () => {
    const defaults = { enabled: true, ducking_level: 0.2, mic_amplifier: 1.0, push_to_talk: false };
    setSettings(defaults);
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('alom-mic-enabled-changed', { detail: true }));
    }
    autoSave(defaults, true);
  };

  // Save settings (manual button)
  const saveSettings = async () => {
    if (saving) return;
    if (debounceTimer.current) clearTimeout(debounceTimer.current);
    setSaving(true);
    setSaved(false);

    const ok = await saveToBackend(settings);
    if (!ok) toast({ type: 'error', message: dict.settingsMic.saveError });
    setSaving(false);
  };

  if (loading) {
    return <div className="p-4 text-studio-text-dim text-sm">{dict.settingsMic.loading}</div>;
  }

  return (
    <div className="flex flex-col h-full bg-studio-surface text-studio-text">
      <div className="flex-1 overflow-y-auto min-h-0 pb-20">
        
        {/* ─── Global Settings ─── */}
        <div className="px-4 py-2 bg-studio-surface-2/50 border-y border-studio-border/50 flex items-center justify-between gap-3">
          <div>
            <h3 className="text-[10px] font-bold text-studio-text-dim uppercase tracking-wider">{dict.settingsMic.title}</h3>
            <p className="text-[9px] text-studio-text-dim/60 mt-0.5">{dict.settingsMic.description}</p>
          </div>
          <button
            type="button"
            onClick={() => {
              const next = !settings.enabled;
              setSettings((prev) => ({ ...prev, enabled: next }));
              if (typeof window !== 'undefined') {
                window.dispatchEvent(new CustomEvent('alom-mic-enabled-changed', { detail: next }));
              }
              autoSave({ enabled: next }, true);
            }}
            data-testid="mic-master-toggle"
            className={`px-3 py-1 rounded-lg text-xs font-bold uppercase tracking-wider transition-all shrink-0 ${
              settings.enabled
                ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                : 'bg-studio-surface-2 text-studio-text-dim border border-studio-border'
            }`}
          >
            {settings.enabled ? 'ON' : 'OFF'}
          </button>
        </div>

        <div className={`p-4 space-y-5 transition-opacity ${!settings.enabled ? 'opacity-45 pointer-events-none' : ''}`}>
          
          {/* Music Ducking Level */}
          <div className="space-y-1.5">
            <div className="flex justify-between items-end">
              <label className="text-xs font-semibold text-studio-accent">
                {t(dict.settingsMic.duckingLabel, { pct: (settings.ducking_level * 100).toFixed(0) })}
              </label>
              <span className="text-[10px] text-studio-text-dim">{dict.settingsMic.muteHint}</span>
            </div>
              <input
                type="range"
                min="0"
                max="1"
                step="0.05"
                className="w-full h-1.5 bg-studio-surface-2 rounded appearance-none accent-studio-accent"
                value={settings.ducking_level}
                onChange={(e) => {
                  const newVal = parseFloat(e.target.value);
                  setSettings(prev => ({ ...prev, ducking_level: newVal }));
                  autoSave({ ducking_level: newVal });
                }}
              />
            <p className="text-[10px] text-studio-text-dim">
              {dict.settingsMic.duckingDesc}
            </p>
          </div>

          {/* Microphone Amplifier */}
          <div className="space-y-1.5 pt-2 border-t border-studio-border/30">
            <div className="flex justify-between items-end">
              <label className="text-xs font-semibold text-studio-accent">
                {t(dict.settingsMic.ampLabel, { val: settings.mic_amplifier.toFixed(1) })}
              </label>
            </div>
              <input
                type="range"
                min="0"
                max="5"
                step="0.1"
                className="w-full h-1.5 bg-studio-surface-2 rounded appearance-none accent-studio-accent"
                value={settings.mic_amplifier}
                onChange={(e) => {
                  const newVal = parseFloat(e.target.value);
                  setSettings(prev => ({ ...prev, mic_amplifier: newVal }));
                  autoSave({ mic_amplifier: newVal });
                }}
              />
            <p className="text-[10px] text-studio-text-dim">
              {dict.settingsMic.ampDesc}
            </p>
          </div>

          {/* Push to Talk */}
          <div className="pt-2 border-t border-studio-border/30">
            <label className="flex items-center gap-2 cursor-pointer group">
              <input
                type="checkbox"
                className="w-3.5 h-3.5 rounded border-studio-border bg-studio-surface-2 text-studio-accent focus:ring-studio-accent focus:ring-offset-studio-surface"
                checked={settings.push_to_talk}
                onChange={(e) => {
                  const newVal = e.target.checked;
                  setSettings(prev => ({ ...prev, push_to_talk: newVal }));
                  autoSave({ push_to_talk: newVal }, true); // immediate save for toggles
                }}
              />
              <span className="text-xs text-studio-text group-hover:text-studio-accent transition-colors">
                {dict.settingsMic.pttLabel}
              </span>
            </label>
            <p className="text-[10px] text-studio-text-dim mt-1 ml-5.5">
              {dict.settingsMic.pttDesc}
            </p>
          </div>

        </div>

        {/* Mic Bed (Looping Background Music) */}
        <SectionHeader
          title={dict.settingsMic.bedSectionTitle}
          description={dict.settingsMic.bedSectionDesc}
        />
        <div data-testid="mic-bed-section" className="p-4 space-y-4">
          <RequirePermission permission="edit_settings" disableInstead>
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                data-testid="mic-bed-enable"
                checked={Boolean(settings.bed_enabled)}
                onChange={(e) => {
                  const val = e.target.checked;
                  setSettings((prev) => ({ ...prev, bed_enabled: val }));
                  autoSave({ bed_enabled: val }, true);
                }}
                className="w-3.5 h-3.5 rounded border-studio-border bg-studio-surface-2 text-studio-accent"
              />
              <span className="text-xs text-studio-text">{dict.settingsMic.bedEnableLabel}</span>
            </label>
          </RequirePermission>

          <div>
            <label className="block text-[11px] font-medium text-studio-text mb-1">
              {dict.settingsMic.bedFileLabel}
            </label>
            <input
              type="text"
              data-testid="mic-bed-filename"
              placeholder={dict.settingsMic.bedFilePlaceholder}
              value={settings.bed_filename || ''}
              onChange={(e) => {
                const val = e.target.value;
                setSettings((prev) => ({ ...prev, bed_filename: val }));
                autoSave({ bed_filename: val || null });
              }}
              className="w-full px-2.5 py-1.5 text-xs rounded bg-studio-surface-2 border border-studio-border text-studio-text"
            />
          </div>

          <div>
            <div className="flex justify-between text-xs mb-1">
              <span className="text-studio-text">
                {t(dict.settingsMic.bedVolumeLabel, { pct: Math.round((settings.bed_volume ?? 0.25) * 100) })}
              </span>
            </div>
            <input
              type="range"
              min="0"
              max="1"
              step="0.05"
              value={settings.bed_volume ?? 0.25}
              onChange={(e) => {
                const val = parseFloat(e.target.value);
                setSettings((prev) => ({ ...prev, bed_volume: val }));
                autoSave({ bed_volume: val });
              }}
              className="w-full h-1.5 bg-studio-surface-2 rounded-lg appearance-none cursor-pointer accent-studio-accent"
            />
          </div>

          <div>
            <div className="flex justify-between text-xs mb-1">
              <span className="text-studio-text">
                {t(dict.settingsMic.bedFadeOutLabel, { ms: settings.bed_fade_out_ms ?? 800 })}
              </span>
            </div>
            <input
              type="range"
              min="0"
              max="3000"
              step="100"
              value={settings.bed_fade_out_ms ?? 800}
              onChange={(e) => {
                const val = parseInt(e.target.value, 10);
                setSettings((prev) => ({ ...prev, bed_fade_out_ms: val }));
                autoSave({ bed_fade_out_ms: val });
              }}
              className="w-full h-1.5 bg-studio-surface-2 rounded-lg appearance-none cursor-pointer accent-studio-accent"
            />
          </div>
        </div>

        {/* Browser Audio Output Routing (setSinkId) */}
        <SectionHeader
          title={dict.settingsMic.routingTitle}
          description={dict.settingsMic.routingDesc}
        />
        <div data-testid="audio-routing-section" className="p-4 space-y-3">
          {!sinkIdSupported && (
            <p className="text-[11px] text-amber-400 bg-amber-500/10 border border-amber-500/20 rounded px-2.5 py-1.5">
              {dict.settingsMic.sinkUnsupported}
            </p>
          )}
          <div>
            <label className="block text-[11px] font-medium text-studio-text mb-1">
              {dict.settingsMic.mainOutputLabel}
            </label>
            <select
              data-testid="main-output-select"
              value={mainAudioDeviceId}
              onChange={(e) => setMainAudioDeviceId(e.target.value)}
              className="w-full px-2.5 py-1.5 text-xs rounded bg-studio-surface-2 border border-studio-border text-studio-text"
            >
              <option value="default">{dict.settingsMic.defaultDevice}</option>
              {outputDevices.map((d, idx) => (
                <option key={d.deviceId || idx} value={d.deviceId}>
                  {d.label || `Audio Output ${idx + 1}`}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-medium text-studio-text mb-1">
              {dict.settingsMic.pflOutputLabel}
            </label>
            <select
              data-testid="pfl-output-select"
              value={pflAudioDeviceId}
              onChange={(e) => setPflAudioDeviceId(e.target.value)}
              className="w-full px-2.5 py-1.5 text-xs rounded bg-studio-surface-2 border border-studio-border text-studio-text"
            >
              <option value="default">{dict.settingsMic.defaultDevice}</option>
              {outputDevices.map((d, idx) => (
                <option key={d.deviceId || idx} value={d.deviceId}>
                  {d.label || `Audio Output ${idx + 1}`}
                </option>
              ))}
            </select>
          </div>
        </div>

      </div>

      {/* Footer Actions */}
      <div className="shrink-0 px-3 pb-3 bg-studio-surface">
        <SettingsSyncBar
          saving={saving}
          saved={saved}
          onRestoreDefaults={resetToDefault}
        />
      </div>
    </div>
  );
}
