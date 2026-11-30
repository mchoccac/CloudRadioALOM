'use client';

import { useState, useEffect, useCallback } from 'react';
import { useToast } from '../../lib/ToastContext';
import { useI18n } from '../../lib/I18nContext';

// Hardcoded API base for local dev matching other components
const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface NetworkRelaySettings {
  relay_url: string;
  relay_mode: string;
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

// ─── Main NetworkRelayPanel ──────────────────────────────────────────────

interface NetworkRelayPanelProps {
  onClose: () => void;
}

export default function NetworkRelayPanel({ onClose }: NetworkRelayPanelProps) {
  const { toast } = useToast();
  const { dict } = useI18n();
  const [settings, setSettings] = useState<NetworkRelaySettings>({
    relay_url: 'http://stream.srg-ssr.ch/m/rsj/mp3_128',
    relay_mode: 'NONE',
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  // Fetch settings
  const fetchData = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/settings/relay`);
      if (res.ok) {
        const data = await res.json();
        setSettings(data);
      }
    } catch (err) {
      console.error('[NetworkRelay] Failed to fetch settings:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  // Save settings
  const saveSettings = async () => {
    if (saving) return;
    setSaving(true);
    setSaved(false);

    try {
      const res = await fetch(`${API_BASE}/api/settings/relay`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(settings),
      });

      if (!res.ok) throw new Error('Failed to save settings');
      
      const data = await res.json();
      setSettings(data);
      
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      console.error('[NetworkRelay] Failed to save settings:', err);
      toast({ type: 'error', message: dict.settingsRelay.saveError });
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="p-4 text-studio-text-dim text-sm">{dict.settingsRelay.loading}</div>;
  }

  const isGlobalActive = settings.relay_mode === 'GLOBAL';

  return (
    <div className="flex flex-col h-full bg-studio-surface text-studio-text">
      <div className="flex-1 overflow-y-auto min-h-0 pb-20">
        
        {/* ─── Global Settings ─── */}
        <SectionHeader 
          title={dict.settingsRelay.title} 
          description={dict.settingsRelay.description} 
        />
        
        <div className="p-4 space-y-6">
          
          {/* Relay URL */}
          <div className="space-y-2">
            <div className="flex justify-between items-end">
              <label className="block text-xs font-bold text-studio-text">{dict.settingsRelay.remoteUrl}</label>
            </div>
            <input
              type="text"
              value={settings.relay_url}
              onChange={(e) => setSettings({ ...settings, relay_url: e.target.value })}
              className="w-full px-3 py-2 bg-studio-surface-2 border border-studio-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-studio-accent font-mono text-cyan-700 dark:text-cyan-300"
              placeholder="http://example.com:8000/live"
            />
            <p className="text-[10px] text-studio-text-dim">
              {dict.settingsRelay.remoteUrlDesc}
            </p>
          </div>

          {/* Relay Mode Toggle */}
          <div className="flex items-center justify-between p-4 bg-studio-surface-2 rounded-xl border border-studio-border">
            <div>
              <div className="text-sm font-bold text-studio-text">{dict.settingsRelay.enableGlobal}</div>
              <div className="text-xs text-studio-text-dim mt-0.5">
                {dict.settingsRelay.enableGlobalDesc}
              </div>
            </div>
            <button
              onClick={() => {
                const newMode = isGlobalActive ? 'NONE' : 'GLOBAL';
                setSettings({ ...settings, relay_mode: newMode });
              }}
              className={`w-12 h-6 rounded-full p-1 transition-colors relative flex items-center shrink-0 ${
                isGlobalActive ? 'bg-studio-accent' : 'bg-studio-border'
              }`}
            >
              <div
                className={`w-4 h-4 bg-white rounded-full shadow-sm transition-transform ${
                  isGlobalActive ? 'translate-x-6' : 'translate-x-0'
                }`}
              />
            </button>
          </div>
          
          {isGlobalActive && (
             <div className="p-3 rounded-lg bg-yellow-500/10 border border-yellow-500/20">
               <div className="text-xs font-bold text-yellow-400">{dict.settingsRelay.activeWarningTitle}</div>
               <div className="text-[10px] text-yellow-400/80 mt-1">
                 {dict.settingsRelay.activeWarningDesc}
               </div>
             </div>
          )}
          
        </div>
      </div>

      {/* ─── Footer (Save Button) ─── */}
      <div className="p-4 border-t border-studio-border bg-studio-surface-2 flex items-center justify-end gap-3 shrink-0">
        <button
          onClick={onClose}
          className="px-4 py-2 text-xs font-bold text-studio-text-dim hover:text-studio-text transition-colors"
        >
          {dict.common.close}
        </button>
        <button
          onClick={saveSettings}
          disabled={saving}
          className={`px-6 py-2 rounded-lg text-xs font-bold transition-all shadow-lg ${
            saved
              ? 'bg-green-500 text-white shadow-green-500/25'
              : 'bg-gradient-to-r from-studio-accent to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white shadow-blue-500/25'
          } ${saving ? 'opacity-50 cursor-not-allowed' : ''}`}
        >
          {saving ? dict.settingsRelay.saving : saved ? dict.settingsRelay.saved : dict.settingsRelay.saveBtn}
        </button>
      </div>
    </div>
  );
}
