'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { useToast } from '../../lib/ToastContext';
import { useI18n } from '../../lib/I18nContext';
import { SettingsSyncBar } from './SettingsSyncBar';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// ─── Types ─────────────────────────────────────────────────────────────

interface SilenceDetectorSettings {
  enabled: boolean;
  length_sec: number;
  threshold_db: number;
  action: string;
  aux_playlist_id: string | null;
  always_load_aux_if_empty: boolean;
  shuffle_aux_before_insert: boolean;
  detect_when_paused: boolean;
  detect_when_stopped: boolean;
}

interface PlaylistInfo {
  id: string;
  name: string;
  track_count: number;
}

// ─── Slider Component ──────────────────────────────────────────────────

function SliderField({
  label,
  value,
  onChange,
  min = 0,
  max = 10000,
  step = 100,
  unit = '',
  tooltip,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  tooltip?: string;
}) {
  return (
    <div className="group">
      <div className="flex items-center justify-between mb-1">
        <label className="text-xs text-studio-text-dim flex items-center gap-1">
          {label}
          {tooltip && (
            <span className="text-[9px] text-studio-text-dim/50 cursor-help hidden group-hover:inline"
                  title={tooltip}>ⓘ</span>
          )}
        </label>
        <div className="flex items-center gap-1">
          <input
            type="text"
            inputMode="numeric"
            value={value}
            onChange={(e) => {
              const v = parseInt(e.target.value.replace(/\D/g, '')) || 0;
              onChange(Math.max(min, Math.min(max, v)));
            }}
            className="w-16 px-2 py-1 text-[10px] font-mono text-right rounded
                       bg-studio-surface-2 border border-studio-border text-studio-text
                       focus:outline-none focus:border-studio-accent"
          />
          {unit && <span className="text-[10px] text-studio-text-dim w-5">{unit}</span>}
        </div>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(parseInt(e.target.value))}
        className="w-full h-1.5 rounded-full appearance-none cursor-pointer
                   bg-studio-surface-2 accent-studio-accent
                   [&::-webkit-slider-thumb]:appearance-none
                   [&::-webkit-slider-thumb]:w-3.5
                   [&::-webkit-slider-thumb]:h-3.5
                   [&::-webkit-slider-thumb]:rounded-full
                   [&::-webkit-slider-thumb]:bg-studio-accent
                   [&::-webkit-slider-thumb]:shadow-lg
                   [&::-webkit-slider-thumb]:cursor-pointer
                   [&::-webkit-slider-thumb]:transition-transform
                   [&::-webkit-slider-thumb]:hover:scale-125"
      />
    </div>
  );
}

// ─── dB Input Component ────────────────────────────────────────────────

function DbInputField({
  label,
  value,
  onChange,
  tooltip,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  tooltip?: string;
}) {
  return (
    <div className="group">
      <div className="flex items-center justify-between mb-1">
        <label className="text-xs text-studio-text-dim flex items-center gap-1">
          {label}
          {tooltip && (
            <span className="text-[9px] text-studio-text-dim/50 cursor-help hidden group-hover:inline"
                  title={tooltip}>ⓘ</span>
          )}
        </label>
        <div className="flex items-center gap-1">
          <input
            type="text"
            inputMode="decimal"
            value={value.toFixed(1)}
            onChange={(e) => {
              const v = parseFloat(e.target.value);
              if (!isNaN(v)) {
                onChange(Math.max(-80, Math.min(0, v)));
              }
            }}
            className="w-16 px-2 py-1 text-[10px] font-mono text-right rounded
                       bg-studio-surface-2 border border-studio-border text-studio-text
                       focus:outline-none focus:border-studio-accent"
          />
          <span className="text-[10px] text-studio-text-dim w-5">dB</span>
        </div>
      </div>
      <input
        type="range"
        min={-80}
        max={0}
        step={1}
        value={value}
        onChange={(e) => onChange(parseFloat(e.target.value))}
        className="w-full h-1.5 rounded-full appearance-none cursor-pointer
                   bg-studio-surface-2 accent-studio-accent
                   [&::-webkit-slider-thumb]:appearance-none
                   [&::-webkit-slider-thumb]:w-3.5
                   [&::-webkit-slider-thumb]:h-3.5
                   [&::-webkit-slider-thumb]:rounded-full
                   [&::-webkit-slider-thumb]:bg-studio-accent
                   [&::-webkit-slider-thumb]:shadow-lg
                   [&::-webkit-slider-thumb]:cursor-pointer
                   [&::-webkit-slider-thumb]:transition-transform
                   [&::-webkit-slider-thumb]:hover:scale-125"
      />
    </div>
  );
}

// ─── Checkbox Component ────────────────────────────────────────────────

function CheckboxField({
  label,
  checked,
  onChange,
  tooltip,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  tooltip?: string;
}) {
  return (
    <label className="flex items-center gap-2 cursor-pointer group">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="rounded border-studio-border bg-studio-surface-2 text-studio-accent
                   focus:ring-studio-accent focus:ring-offset-0"
      />
      <span className="text-xs text-studio-text group-hover:text-studio-text-dim transition-colors">
        {label}
      </span>
      {tooltip && (
        <span className="text-[9px] text-studio-text-dim/50 cursor-help hidden group-hover:inline"
              title={tooltip}>ⓘ</span>
      )}
    </label>
  );
}

// ─── Section Header ────────────────────────────────────────────────────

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

// ─── Main SilenceDetectorPanel ─────────────────────────────────────────

interface SilenceDetectorPanelProps {
  onClose: () => void;
}

export function SilenceDetectorPanel({ onClose }: SilenceDetectorPanelProps) {
  const { toast } = useToast();
  const { dict } = useI18n();
  const [settings, setSettings] = useState<SilenceDetectorSettings>({
    enabled: false,
    length_sec: 120,
    threshold_db: -70.0,
    action: 'play_next_track',
    aux_playlist_id: null,
    always_load_aux_if_empty: false,
    shuffle_aux_before_insert: false,
    detect_when_paused: false,
    detect_when_stopped: false,
  });
  const [playlists, setPlaylists] = useState<PlaylistInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const loadedRef = useRef(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Fetch settings and playlists
  const fetchData = useCallback(async () => {
    try {
      const [settingsRes, playlistsRes] = await Promise.all([
        fetch(`${API_BASE}/api/settings/silence-detector`),
        fetch(`${API_BASE}/api/playlists`),
      ]);

      if (settingsRes.ok) {
        const data = await settingsRes.json();
        setSettings(data);
      }

      if (playlistsRes.ok) {
        const data = await playlistsRes.json();
        setPlaylists(data.playlists || data);
      }
    } catch (err) {
      console.error('[SilenceDetector] Failed to fetch data:', err);
    } finally {
      loadedRef.current = true;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const persistSettings = useCallback(async (next: SilenceDetectorSettings) => {
    setSaving(true);
    setSaved(false);
    try {
      const res = await fetch(`${API_BASE}/api/settings/silence-detector`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(next),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSaved(true);
      setTimeout(() => setSaved(false), 1800);
    } catch (err) {
      console.error('[SilenceDetector] Failed to save settings:', err);
      toast({ type: 'error', message: 'Error saving settings' });
    } finally {
      setSaving(false);
    }
  }, [toast]);

  // Real-time debounced auto-save whenever settings change after initial load
  useEffect(() => {
    if (!loadedRef.current) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      persistSettings(settings);
    }, 350);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [settings, persistSettings]);

  const handleRestoreDefaults = useCallback(async () => {
    const defaults: SilenceDetectorSettings = {
      enabled: false,
      length_sec: 120,
      threshold_db: -70,
      action: 'play_next_track',
      aux_playlist_id: '',
      always_load_aux_if_empty: false,
      shuffle_aux_before_insert: false,
      detect_when_paused: false,
      detect_when_stopped: false,
    };
    setSettings(defaults);
    await persistSettings(defaults);
  }, [persistSettings]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full py-20">
        <div className="w-6 h-6 border-2 border-studio-accent/30 border-t-studio-accent rounded-full animate-spin" />
      </div>
    );
  }

  return (
    <div className="text-studio-text">
      {/* ─── Silence Detector Settings ─── */}
      <SectionHeader
        title={dict.settingsSilence.title}
        description={dict.settingsSilence.description}
      />

      <div className="p-4 space-y-5">
        {/* Enable Toggle */}
        <div className="flex items-center justify-between">
          <label className="text-xs text-studio-text-dim font-medium">{dict.settingsSilence.title}</label>
          <label className="relative inline-flex items-center cursor-pointer">
            <input
              type="checkbox"
              checked={settings.enabled}
              onChange={(e) => setSettings((s) => ({ ...s, enabled: e.target.checked }))}
              className="sr-only peer"
            />
            <div className="w-9 h-5 rounded-full peer
                            bg-studio-surface-2 border border-studio-border
                            peer-checked:bg-studio-accent peer-checked:border-studio-accent
                            after:content-[''] after:absolute after:top-[2px] after:left-[2px]
                            after:bg-white after:rounded-full after:h-4 after:w-4
                            after:transition-all peer-checked:after:translate-x-full" />
          </label>
        </div>

        {settings.enabled && (
          <>
            {/* Detect when paused */}
            <CheckboxField
              label={dict.settingsSilence.detectPaused}
              checked={settings.detect_when_paused}
              onChange={(v) => setSettings((s) => ({ ...s, detect_when_paused: v }))}
              tooltip={dict.settingsSilence.detectPausedTip}
            />

            {/* Detect when stopped */}
            <CheckboxField
              label={dict.settingsSilence.detectStopped}
              checked={settings.detect_when_stopped}
              onChange={(v) => setSettings((s) => ({ ...s, detect_when_stopped: v }))}
              tooltip={dict.settingsSilence.detectStoppedTip}
            />

            {/* Length of Silence */}
            <SliderField
              label={dict.settingsSilence.lengthLabel}
              value={settings.length_sec}
              onChange={(v) => setSettings((s) => ({ ...s, length_sec: v }))}
              min={1}
              max={600}
              step={5}
              unit="s"
              tooltip={dict.settingsSilence.lengthTip}
            />

            {/* Silence Threshold */}
            <DbInputField
              label={dict.settingsSilence.thresholdLabel}
              value={settings.threshold_db}
              onChange={(v) => setSettings((s) => ({ ...s, threshold_db: v }))}
              tooltip={dict.settingsSilence.thresholdTip}
            />

            {/* Action */}
            <div>
              <label className="block text-xs text-studio-text-dim mb-1">{dict.settingsSilence.actionLabel}</label>
              <select
                value={settings.action}
                onChange={(e) => setSettings((s) => ({ ...s, action: e.target.value }))}
                className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                           text-studio-text focus:outline-none focus:border-studio-accent"
              >
                <option value="play_next_track">{dict.settingsSilence.actionPlayNext}</option>
                <option value="repeat_playlist">{dict.settingsSilence.actionRepeat}</option>
                <option value="load_auxiliary_playlist">{dict.settingsSilence.actionLoadAux}</option>
              </select>
            </div>

            {/* Auxiliary Playlist Options */}
            {settings.action === 'load_auxiliary_playlist' && (
              <div className="space-y-4 pl-2 border-l-2 border-studio-accent/30">
                {/* Auxiliary Playlist Selector */}
                <div>
                  <label className="block text-xs text-studio-text-dim mb-1">{dict.settingsSilence.auxPlaylistLabel}</label>
                  <select
                    value={settings.aux_playlist_id || ''}
                    onChange={(e) => setSettings((s) => ({ ...s, aux_playlist_id: e.target.value || null }))}
                    className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                               text-studio-text focus:outline-none focus:border-studio-accent"
                  >
                    <option value="">{dict.settingsSilence.selectPlaylist}</option>
                    {playlists.map((pl) => (
                      <option key={pl.id} value={pl.id}>
                        {pl.name} ({pl.track_count})
                      </option>
                    ))}
                  </select>
                  {playlists.length === 0 && (
                    <p className="text-[10px] text-studio-text-dim/60 mt-1">
                      {dict.settingsSilence.noPlaylists}
                    </p>
                  )}
                </div>

                {/* Always load aux if main empty */}
                <CheckboxField
                  label={dict.settingsSilence.alwaysLoadAux}
                  checked={settings.always_load_aux_if_empty}
                  onChange={(v) => setSettings((s) => ({ ...s, always_load_aux_if_empty: v }))}
                  tooltip={dict.settingsSilence.alwaysLoadAuxTip}
                />

                {/* Shuffle aux before insert */}
                <CheckboxField
                  label={dict.settingsSilence.shuffleAux}
                  checked={settings.shuffle_aux_before_insert}
                  onChange={(v) => setSettings((s) => ({ ...s, shuffle_aux_before_insert: v }))}
                  tooltip={dict.settingsSilence.shuffleAuxTip}
                />
              </div>
            )}
          </>
        )}

        <SettingsSyncBar
          saving={saving}
          saved={saved}
          onRestoreDefaults={handleRestoreDefaults}
        />
      </div>

      {/* ─── Info Section ─── */}
      <SectionHeader
        title={dict.settingsSilence.aboutTitle}
        description={dict.settingsSilence.aboutDesc}
      />

      <div className="px-4 py-3 space-y-2">
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">{dict.settingsSilence.howItWorks}</strong> {dict.settingsSilence.howItWorksBody}
        </p>
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">{dict.settingsSilence.actionsHeading}</strong>
        </p>
        <ul className="text-[10px] text-studio-text-dim/70 leading-relaxed list-disc list-inside space-y-1">
          <li><strong className="text-studio-text-dim">{dict.settingsSilence.actionPlayNext}</strong> — {dict.settingsSilence.actionPlayNextDesc}</li>
          <li><strong className="text-studio-text-dim">{dict.settingsSilence.actionRepeat}</strong> — {dict.settingsSilence.actionRepeatDesc}</li>
          <li><strong className="text-studio-text-dim">{dict.settingsSilence.actionLoadAux}</strong> — {dict.settingsSilence.actionLoadAuxDesc}</li>
        </ul>
      </div>
    </div>
  );
}
