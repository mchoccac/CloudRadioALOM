'use client';

import { useState, useEffect, useCallback } from 'react';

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
        // API returns { playlists: [...], total: N }
        setPlaylists(data.playlists || data);
      }
    } catch (err) {
      console.error('[SilenceDetector] Failed to fetch data:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  // Save settings
  const handleSave = async () => {
    setSaving(true);
    setSaved(false);
    try {
      const res = await fetch(`${API_BASE}/api/settings/silence-detector`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(settings),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      console.error('[SilenceDetector] Failed to save settings:', err);
      alert('Error saving settings');
    } finally {
      setSaving(false);
    }
  };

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
        title="Silence Detector"
        description="Define actions to be taken on silence (when nothing is playing in the playlist)"
      />

      <div className="p-4 space-y-5">
        {/* Enable Toggle */}
        <div className="flex items-center justify-between">
          <label className="text-xs text-studio-text-dim font-medium">Silence Detector</label>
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
              label="Detect silence also when paused"
              checked={settings.detect_when_paused}
              onChange={(v) => setSettings((s) => ({ ...s, detect_when_paused: v }))}
              tooltip="When enabled, silence detection will also work when the player is paused (not just when playing)"
            />

            {/* Detect when stopped */}
            <CheckboxField
              label="Detect silence also when stopped"
              checked={settings.detect_when_stopped}
              onChange={(v) => setSettings((s) => ({ ...s, detect_when_stopped: v }))}
              tooltip="When enabled, silence detection will also work when the player is stopped (queue is empty). Useful to auto-load an auxiliary playlist when nothing is playing"
            />

            {/* Length of Silence */}
            <SliderField
              label="Length of Silence"
              value={settings.length_sec}
              onChange={(v) => setSettings((s) => ({ ...s, length_sec: v }))}
              min={1}
              max={600}
              step={5}
              unit="s"
              tooltip="How long the audio level must be below the threshold before triggering an action"
            />

            {/* Silence Threshold */}
            <DbInputField
              label="Silence Threshold"
              value={settings.threshold_db}
              onChange={(v) => setSettings((s) => ({ ...s, threshold_db: v }))}
              tooltip="Sound level threshold in dB. If the output level is below this, it's considered silence"
            />

            {/* Action */}
            <div>
              <label className="block text-xs text-studio-text-dim mb-1">Action upon silence detection</label>
              <select
                value={settings.action}
                onChange={(e) => setSettings((s) => ({ ...s, action: e.target.value }))}
                className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                           text-studio-text focus:outline-none focus:border-studio-accent"
              >
                <option value="play_next_track">Play next track</option>
                <option value="repeat_playlist">Repeat playlist</option>
                <option value="load_auxiliary_playlist">Load auxiliary playlist</option>
              </select>
            </div>

            {/* Auxiliary Playlist Options */}
            {settings.action === 'load_auxiliary_playlist' && (
              <div className="space-y-4 pl-2 border-l-2 border-studio-accent/30">
                {/* Auxiliary Playlist Selector */}
                <div>
                  <label className="block text-xs text-studio-text-dim mb-1">Auxiliary playlist</label>
                  <select
                    value={settings.aux_playlist_id || ''}
                    onChange={(e) => setSettings((s) => ({ ...s, aux_playlist_id: e.target.value || null }))}
                    className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                               text-studio-text focus:outline-none focus:border-studio-accent"
                  >
                    <option value="">Select a playlist...</option>
                    {playlists.map((pl) => (
                      <option key={pl.id} value={pl.id}>
                        {pl.name} ({pl.track_count} tracks)
                      </option>
                    ))}
                  </select>
                  {playlists.length === 0 && (
                    <p className="text-[10px] text-studio-text-dim/60 mt-1">
                      No playlists found. Create one in the Saved Playlists panel.
                    </p>
                  )}
                </div>

                {/* Always load aux if main empty */}
                <CheckboxField
                  label="Always load auxiliary playlist if main playlist is empty"
                  checked={settings.always_load_aux_if_empty}
                  onChange={(v) => setSettings((s) => ({ ...s, always_load_aux_if_empty: v }))}
                  tooltip="If the main playlist is empty when silence is detected, the auxiliary playlist will be loaded"
                />

                {/* Shuffle aux before insert */}
                <CheckboxField
                  label="Shuffle the auxiliary playlist before inserting"
                  checked={settings.shuffle_aux_before_insert}
                  onChange={(v) => setSettings((s) => ({ ...s, shuffle_aux_before_insert: v }))}
                  tooltip="Randomize the order of tracks from the auxiliary playlist before adding them to the queue"
                />
              </div>
            )}
          </>
        )}

        {/* Save button */}
        <button
          onClick={handleSave}
          disabled={saving}
          className="w-full px-4 py-2 text-xs font-medium rounded
                     bg-studio-accent text-white hover:bg-studio-accent-hover
                     disabled:opacity-40 disabled:cursor-not-allowed
                     transition-colors"
        >
          {saving ? 'Saving...' : saved ? '✓ Saved!' : 'Save Settings'}
        </button>
      </div>

      {/* ─── Info Section ─── */}
      <SectionHeader
        title="About Silence Detector"
        description="The silence detector checks the output sound level and if it's below the defined threshold, it will perform an action."
      />

      <div className="px-4 py-3 space-y-2">
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">How it works:</strong> The engine monitors the audio output level in real-time.
          If the level stays below the configured threshold for the specified duration, the configured action is triggered.
        </p>
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">Actions:</strong>
        </p>
        <ul className="text-[10px] text-studio-text-dim/70 leading-relaxed list-disc list-inside space-y-1">
          <li><strong className="text-studio-text-dim">Play next track</strong> — Skips to the next track in the queue</li>
          <li><strong className="text-studio-text-dim">Repeat playlist</strong> — Restarts the current playlist from the beginning</li>
          <li><strong className="text-studio-text-dim">Load auxiliary playlist</strong> — Loads a saved playlist into the queue</li>
        </ul>
      </div>
    </div>
  );
}
