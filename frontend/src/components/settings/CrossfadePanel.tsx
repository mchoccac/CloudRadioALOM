'use client';

import { useState, useEffect, useCallback } from 'react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// ─── Types ─────────────────────────────────────────────────────────────

interface CrossfadeSettings {
  fade_in_ms: number;
  fade_out_ms: number;
  mix_point_ms: number;
  trigger_mix_at_db: number;
  start_fade_out_on_mix: boolean;
}

interface FileTypeInfo {
  id: string;
  name: string;
  color_hex: string;
  fade_in_ms: number;
  fade_out_ms: number;
  mix_point_ms: number;
  override_previous_mix: boolean;
  treat_as_music: boolean;
  treat_as_voice: boolean;
}

// ─── Slider Component ──────────────────────────────────────────────────

function SliderField({
  label,
  value,
  onChange,
  min = 0,
  max = 10000,
  step = 100,
  unit = 'ms',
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
          <span className="text-[10px] text-studio-text-dim w-5">{unit}</span>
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
                onChange(Math.max(-60, Math.min(0, v)));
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
        min={-60}
        max={0}
        step={0.5}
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

// ─── Main CrossfadePanel ───────────────────────────────────────────────

interface CrossfadePanelProps {
  onClose: () => void;
}

export function CrossfadePanel({ onClose }: CrossfadePanelProps) {
  const [settings, setSettings] = useState<CrossfadeSettings>({
    fade_in_ms: 3000,
    fade_out_ms: 3000,
    mix_point_ms: 2500,
    trigger_mix_at_db: -14.0,
    start_fade_out_on_mix: true,
  });
  const [fileTypes, setFileTypes] = useState<FileTypeInfo[]>([]);
  const [selectedFileTypeId, setSelectedFileTypeId] = useState<string>('');
  const [fileTypeOverrides, setFileTypeOverrides] = useState<Partial<FileTypeInfo>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  // Fetch settings and file types
  const fetchData = useCallback(async () => {
    try {
      const [settingsRes, fileTypesRes] = await Promise.all([
        fetch(`${API_BASE}/api/settings/crossfade`),
        fetch(`${API_BASE}/api/library/file-types`),
      ]);

      if (settingsRes.ok) {
        const data = await settingsRes.json();
        setSettings(data);
      }

      if (fileTypesRes.ok) {
        const data = await fileTypesRes.json();
        setFileTypes(data);
      }
    } catch (err) {
      console.error('[Crossfade] Failed to fetch data:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  // Fetch file type details when selected
  useEffect(() => {
    if (!selectedFileTypeId) {
      setFileTypeOverrides({});
      return;
    }
    const ft = fileTypes.find((f) => f.id === selectedFileTypeId);
    if (ft) {
      setFileTypeOverrides({
        fade_in_ms: ft.fade_in_ms,
        fade_out_ms: ft.fade_out_ms,
        mix_point_ms: ft.mix_point_ms,
        override_previous_mix: ft.override_previous_mix,
      });
    }
  }, [selectedFileTypeId, fileTypes]);

  // Save global settings
  const handleSaveGlobal = async () => {
    setSaving(true);
    setSaved(false);
    try {
      const res = await fetch(`${API_BASE}/api/settings/crossfade`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(settings),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      console.error('[Crossfade] Failed to save settings:', err);
      alert('Error saving settings');
    } finally {
      setSaving(false);
    }
  };

  // Save file type overrides
  const handleSaveFileType = async () => {
    if (!selectedFileTypeId) return;
    setSaving(true);
    try {
      const res = await fetch(`${API_BASE}/api/settings/file-types/${selectedFileTypeId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(fileTypeOverrides),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      // Refresh file types
      fetchData();
    } catch (err) {
      console.error('[Crossfade] Failed to save file type:', err);
      alert('Error saving file type overrides');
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

  const selectedFileType = fileTypes.find((f) => f.id === selectedFileTypeId);

  return (
    <div className="text-studio-text">
      {/* ─── Global Crossfade Settings ─── */}
      <SectionHeader
        title="Crossfade Defaults"
        description="Global crossfade settings applied to all tracks unless overridden by file type"
      />

      <div className="p-4 space-y-5">
        {/* Fade In */}
        <SliderField
          label="Fade In"
          value={settings.fade_in_ms}
          onChange={(v) => setSettings((s) => ({ ...s, fade_in_ms: v }))}
          min={0}
          max={10000}
          step={100}
          tooltip="Period at the start of a track when the volume gradually increases from silence to full level"
        />

        {/* Mix Point */}
        <SliderField
          label="Mix Point"
          value={settings.mix_point_ms}
          onChange={(v) => setSettings((s) => ({ ...s, mix_point_ms: v }))}
          min={0}
          max={10000}
          step={100}
          tooltip="The moment before the end of a track when the next track starts playing, overlapping with the current track"
        />

        {/* Trigger mix at */}
        <div className="space-y-2">
          <CheckboxField
            label="Trigger mix at"
            checked={settings.trigger_mix_at_db > -60}
            onChange={(checked) => {
              setSettings((s) => ({
                ...s,
                trigger_mix_at_db: checked ? -14.0 : -60.0,
              }));
            }}
            tooltip="Based on a sound level. The Mix point value controls the minimum overlap duration"
          />
          {settings.trigger_mix_at_db > -60 && (
            <div className="pl-6">
              <DbInputField
                label="Trigger Level"
                value={settings.trigger_mix_at_db}
                onChange={(v) => setSettings((s) => ({ ...s, trigger_mix_at_db: v }))}
                tooltip="Sound level threshold to trigger the mix (default: -14dB)"
              />
            </div>
          )}
        </div>

        {/* Fade Out */}
        <SliderField
          label="Fade Out"
          value={settings.fade_out_ms}
          onChange={(v) => setSettings((s) => ({ ...s, fade_out_ms: v }))}
          min={0}
          max={10000}
          step={100}
          tooltip="Period at the end of a track when the volume gradually decreases from full level to silence"
        />

        {/* Start fading out on mix */}
        <CheckboxField
          label="Start fading out on mix"
          checked={settings.start_fade_out_on_mix}
          onChange={(v) => setSettings((s) => ({ ...s, start_fade_out_on_mix: v }))}
          tooltip="The fade out will start at the same time as Mix. If enabled, the fade out value defines the fade-out duration"
        />

        {/* Save button */}
        <button
          onClick={handleSaveGlobal}
          disabled={saving}
          className="w-full px-4 py-2 text-xs font-medium rounded
                     bg-studio-accent text-white hover:bg-studio-accent-hover
                     disabled:opacity-40 disabled:cursor-not-allowed
                     transition-colors"
        >
          {saving ? 'Saving...' : saved ? '✓ Saved!' : 'Save Global Settings'}
        </button>
      </div>

      {/* ─── File Type Overrides ─── */}
      <SectionHeader
        title="File Type Overrides"
        description="Define crossfade settings for each file type. Select a file type below to customize."
      />

      <div className="p-4 space-y-4">
        {/* File Type Selector */}
        <div>
          <label className="block text-xs text-studio-text-dim mb-1">File Type</label>
          <select
            value={selectedFileTypeId}
            onChange={(e) => setSelectedFileTypeId(e.target.value)}
            className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                       text-studio-text focus:outline-none focus:border-studio-accent"
          >
            <option value="">Select a file type...</option>
            {fileTypes.map((ft) => (
              <option key={ft.id} value={ft.id}>
                {ft.name}
              </option>
            ))}
          </select>
          {fileTypes.length === 0 && (
            <p className="text-[10px] text-studio-text-dim/60 mt-1">
              No file types defined. Create them in the Music Library settings.
            </p>
          )}
        </div>

        {/* File Type Override Controls */}
        {selectedFileType && (
          <div className="space-y-4 pl-2 border-l-2 border-studio-accent/30">
            <p className="text-[10px] text-studio-text-dim italic">
              Override global crossfade for "{selectedFileType.name}" files.
              Set to -1 to use global default.
            </p>

            <SliderField
              label="Fade In Override"
              value={fileTypeOverrides.fade_in_ms ?? -1}
              onChange={(v) => setFileTypeOverrides((s) => ({ ...s, fade_in_ms: v }))}
              min={-1}
              max={10000}
              step={100}
              tooltip="Override fade in for this file type. -1 = use global default"
            />

            <SliderField
              label="Fade Out Override"
              value={fileTypeOverrides.fade_out_ms ?? -1}
              onChange={(v) => setFileTypeOverrides((s) => ({ ...s, fade_out_ms: v }))}
              min={-1}
              max={10000}
              step={100}
              tooltip="Override fade out for this file type. -1 = use global default"
            />

            <SliderField
              label="Mix Point Override"
              value={fileTypeOverrides.mix_point_ms ?? -1}
              onChange={(v) => setFileTypeOverrides((s) => ({ ...s, mix_point_ms: v }))}
              min={-1}
              max={10000}
              step={100}
              tooltip="Override mix point for this file type. -1 = use global default"
            />

            <CheckboxField
              label="Override previous track mix"
              checked={fileTypeOverrides.override_previous_mix ?? false}
              onChange={(v) => setFileTypeOverrides((s) => ({ ...s, override_previous_mix: v }))}
              tooltip="Overrides the previous track's mix point to control how many tracks overlap. Useful for commercials and jingles to avoid long overlap with the preceding music track"
            />

            <button
              onClick={handleSaveFileType}
              disabled={saving}
              className="w-full px-4 py-2 text-xs font-medium rounded
                         bg-studio-accent/20 text-studio-accent border border-studio-accent/30
                         hover:bg-studio-accent/30 disabled:opacity-40 disabled:cursor-not-allowed
                         transition-colors"
            >
              {saving ? 'Saving...' : `Save "${selectedFileType.name}" Overrides`}
            </button>
          </div>
        )}
      </div>

      {/* ─── Info Section ─── */}
      <SectionHeader
        title="About Crossfading"
        description="Crossfading allows you to define the mix (overlap) point, and fade in/out parameters for music and other files."
      />

      <div className="px-4 py-3 space-y-2">
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">Important!</strong> For Containers, custom fading settings for file types are not applied.
        </p>
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          The <strong className="text-studio-text-dim">Trigger mix at</strong> setting is based on a sound level (default setting is -14dB).
          The <strong className="text-studio-text-dim">Mix point</strong> option must be turned on, too.
          If the Trigger mix at option is turned on, the Mix point value (2.5 seconds by default) controls the minimum overlap duration.
        </p>
      </div>
    </div>
  );
}
