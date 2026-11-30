'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { useToast } from '../../lib/ToastContext';
import { useI18n } from '../../lib/I18nContext';

// Hardcoded API base for local dev matching other components
const API_BASE = 'http://localhost:8000';

interface MicrophoneSettings {
  ducking_level: number;
  mic_amplifier: number;
  push_to_talk: boolean;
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
  const [settings, setSettings] = useState<MicrophoneSettings>({
    ducking_level: 0.2,
    mic_amplifier: 1.0,
    push_to_talk: false,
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
    const defaults = { ducking_level: 0.2, mic_amplifier: 1.0, push_to_talk: false };
    setSettings(defaults);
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
        <SectionHeader 
          title={dict.settingsMic.title} 
          description={dict.settingsMic.description}
        />
        
        <div className="p-4 space-y-5">
          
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

      </div>

      {/* Footer Actions */}
      <div className="shrink-0 p-3 bg-studio-surface border-t border-studio-border flex items-center justify-between gap-2">
        <button
          onClick={resetToDefault}
          className="px-3 py-1.5 text-xs text-studio-text-dim hover:text-studio-text transition-colors"
        >
          {dict.settingsMic.defaultBtn}
        </button>
        <div className="flex justify-end gap-2">
          <button
            onClick={onClose}
            className="px-4 py-1.5 text-xs text-studio-text-dim hover:text-studio-text transition-colors"
          >
            {dict.common.close}
          </button>
        <button
          onClick={saveSettings}
          disabled={saving}
          className={`px-4 py-1.5 text-xs rounded transition-colors ${
            saved
              ? 'bg-green-500/20 text-green-400 border border-green-500/30'
              : 'bg-studio-accent text-white hover:bg-studio-accent/90'
          }`}
        >
          {saving ? dict.settingsMic.saving : saved ? dict.settingsMic.saved : dict.settingsMic.saveBtn}
        </button>
        </div>
      </div>
    </div>
  );
}
