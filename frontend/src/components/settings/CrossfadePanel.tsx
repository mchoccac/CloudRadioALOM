'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { useToast } from '../../lib/ToastContext';
import { useI18n } from '../../lib/I18nContext';
import { SettingsSyncBar } from './SettingsSyncBar';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// ─── Types ─────────────────────────────────────────────────────────────

interface CrossfadeSettings {
  enabled: boolean;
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
  const { toast } = useToast();
  const { dict, t } = useI18n();
  const [settings, setSettings] = useState<CrossfadeSettings>({
    enabled: true,
    fade_in_ms: 3000,
    fade_out_ms: 3000,
    mix_point_ms: 2500,
    trigger_mix_at_db: -14.0,
    start_fade_out_on_mix: true,
  });
  const [fileTypes, setFileTypes] = useState<FileTypeInfo[]>([]);
  const [selectedFileTypeId, setSelectedFileTypeId] = useState<string>('');
  const [fileTypeOverrides, setFileTypeOverrides] = useState<Partial<FileTypeInfo>>({});
  const [autoIntro, setAutoIntro] = useState({
    enabled: false,
    sweeper_category: 'Jingle',
    duck_volume: 0.35,
    min_intro_ms: 3000,
    safety_margin_ms: 200,
  });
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

  const loadedGlobalRef = useRef(false);
  const loadedAutoIntroRef = useRef(false);
  const loadedFileTypeRef = useRef(false);
  const globalTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const autoIntroTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const fileTypeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    fetchData().finally(() => {
      loadedGlobalRef.current = true;
    });
    fetch(`${API_BASE}/api/settings/auto-intro`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setAutoIntro(d);
      })
      .catch(() => {})
      .finally(() => {
        loadedAutoIntroRef.current = true;
      });
  }, [fetchData]);

  // Fetch file type details when selected
  useEffect(() => {
    loadedFileTypeRef.current = false;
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
      setTimeout(() => {
        loadedFileTypeRef.current = true;
      }, 0);
    }
  }, [selectedFileTypeId, fileTypes]);

  const persistGlobal = useCallback(async (next: CrossfadeSettings) => {
    setSaving(true);
    setSaved(false);
    try {
      const res = await fetch(`${API_BASE}/api/settings/crossfade`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(next),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSaved(true);
      setTimeout(() => setSaved(false), 1800);
    } catch (err) {
      console.error('[Crossfade] Failed to save settings:', err);
      toast({ type: 'error', message: dict.settingsCrossfade.saveError });
    } finally {
      setSaving(false);
    }
  }, [dict.settingsCrossfade.saveError, toast]);

  useEffect(() => {
    if (!loadedGlobalRef.current) return;
    if (globalTimerRef.current) clearTimeout(globalTimerRef.current);
    globalTimerRef.current = setTimeout(() => {
      persistGlobal(settings);
    }, 300);
    return () => {
      if (globalTimerRef.current) clearTimeout(globalTimerRef.current);
    };
  }, [settings, persistGlobal]);

  useEffect(() => {
    if (!loadedAutoIntroRef.current) return;
    if (autoIntroTimerRef.current) clearTimeout(autoIntroTimerRef.current);
    autoIntroTimerRef.current = setTimeout(async () => {
      setSaving(true);
      try {
        const res = await fetch(`${API_BASE}/api/settings/auto-intro`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(autoIntro),
        });
        if (res.ok) {
          setSaved(true);
          setTimeout(() => setSaved(false), 1800);
        }
      } finally {
        setSaving(false);
      }
    }, 300);
    return () => {
      if (autoIntroTimerRef.current) clearTimeout(autoIntroTimerRef.current);
    };
  }, [autoIntro]);

  useEffect(() => {
    if (!loadedFileTypeRef.current || !selectedFileTypeId) return;
    if (fileTypeTimerRef.current) clearTimeout(fileTypeTimerRef.current);
    fileTypeTimerRef.current = setTimeout(async () => {
      setSaving(true);
      try {
        const res = await fetch(`${API_BASE}/api/settings/file-types/${selectedFileTypeId}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(fileTypeOverrides),
        });
        if (res.ok) {
          setSaved(true);
          setTimeout(() => setSaved(false), 1800);
        }
      } finally {
        setSaving(false);
      }
    }, 300);
    return () => {
      if (fileTypeTimerRef.current) clearTimeout(fileTypeTimerRef.current);
    };
  }, [fileTypeOverrides, selectedFileTypeId]);

  const handleRestoreDefaults = useCallback(async () => {
    const defaultGlobal: CrossfadeSettings = {
      enabled: true,
      fade_in_ms: 3000,
      fade_out_ms: 3000,
      mix_point_ms: 2500,
      trigger_mix_at_db: -14.0,
      start_fade_out_on_mix: true,
    };
    const defaultAutoIntro = {
      enabled: false,
      sweeper_category: 'Jingle',
      duck_volume: 0.35,
      min_intro_ms: 3000,
      safety_margin_ms: 200,
    };
    setSettings(defaultGlobal);
    setAutoIntro(defaultAutoIntro);
    await persistGlobal(defaultGlobal);
    await fetch(`${API_BASE}/api/settings/auto-intro`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(defaultAutoIntro),
    });
  }, [persistGlobal]);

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
      <div className="px-4 py-2 bg-studio-surface-2/50 border-y border-studio-border/50 flex items-center justify-between gap-3">
        <div>
          <h3 className="text-[10px] font-bold text-studio-text-dim uppercase tracking-wider">{dict.settingsCrossfade.title}</h3>
          <p className="text-[9px] text-studio-text-dim/60 mt-0.5">{dict.settingsCrossfade.description}</p>
        </div>
        <button
          type="button"
          onClick={() => setSettings((s) => ({ ...s, enabled: !s.enabled }))}
          data-testid="crossfade-master-toggle"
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
        {/* Fade In */}
        <SliderField
          label={dict.settingsCrossfade.fadeIn}
          value={settings.fade_in_ms}
          onChange={(v) => setSettings((s) => ({ ...s, fade_in_ms: v }))}
          min={0}
          max={10000}
          step={100}
          tooltip={dict.settingsCrossfade.fadeInTip}
        />

        {/* Mix Point */}
        <SliderField
          label={dict.settingsCrossfade.mixPoint}
          value={settings.mix_point_ms}
          onChange={(v) => setSettings((s) => ({ ...s, mix_point_ms: v }))}
          min={0}
          max={10000}
          step={100}
          tooltip={dict.settingsCrossfade.mixPointTip}
        />

        {/* Trigger mix at */}
        <div className="space-y-2">
          <CheckboxField
            label={dict.settingsCrossfade.triggerMixAt}
            checked={settings.trigger_mix_at_db > -60}
            onChange={(checked) => {
              setSettings((s) => ({
                ...s,
                trigger_mix_at_db: checked ? -14.0 : -60.0,
              }));
            }}
            tooltip={dict.settingsCrossfade.triggerMixAtTip}
          />
          {settings.trigger_mix_at_db > -60 && (
            <div className="pl-6">
              <DbInputField
                label={dict.settingsCrossfade.triggerLevel}
                value={settings.trigger_mix_at_db}
                onChange={(v) => setSettings((s) => ({ ...s, trigger_mix_at_db: v }))}
                tooltip={dict.settingsCrossfade.triggerLevelTip}
              />
            </div>
          )}
        </div>

        {/* Fade Out */}
        <SliderField
          label={dict.settingsCrossfade.fadeOut}
          value={settings.fade_out_ms}
          onChange={(v) => setSettings((s) => ({ ...s, fade_out_ms: v }))}
          min={0}
          max={10000}
          step={100}
          tooltip={dict.settingsCrossfade.fadeOutTip}
        />

        {/* Start fading out on mix */}
        <CheckboxField
          label={dict.settingsCrossfade.startFadeOutOnMix}
          checked={settings.start_fade_out_on_mix}
          onChange={(v) => setSettings((s) => ({ ...s, start_fade_out_on_mix: v }))}
          tooltip={dict.settingsCrossfade.startFadeOutOnMixTip}
        />
      </div>

      {/* ─── File Type Overrides ─── */}
      <SectionHeader
        title={dict.settingsCrossfade.overridesTitle}
        description={dict.settingsCrossfade.overridesDesc}
      />

      <div className="p-4 space-y-4">
        {/* File Type Selector */}
        <div>
          <label className="block text-xs text-studio-text-dim mb-1">{dict.settingsCrossfade.fileTypeLabel}</label>
          <select
            value={selectedFileTypeId}
            onChange={(e) => setSelectedFileTypeId(e.target.value)}
            className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                       text-studio-text focus:outline-none focus:border-studio-accent"
          >
            <option value="">{dict.settingsCrossfade.selectFileType}</option>
            {fileTypes.map((ft) => (
              <option key={ft.id} value={ft.id}>
                {ft.name}
              </option>
            ))}
          </select>
          {fileTypes.length === 0 && (
            <p className="text-[10px] text-studio-text-dim/60 mt-1">
              {dict.settingsCrossfade.noFileTypesHint}
            </p>
          )}
        </div>

        {/* File Type Override Controls */}
        {selectedFileType && (
          <div className="space-y-4 pl-2 border-l-2 border-studio-accent/30">
            <p className="text-[10px] text-studio-text-dim italic">
              {t(dict.settingsCrossfade.overrideHint, { name: selectedFileType.name })}
            </p>

            <SliderField
              label={dict.settingsCrossfade.fadeInOverride}
              value={fileTypeOverrides.fade_in_ms ?? -1}
              onChange={(v) => setFileTypeOverrides((s) => ({ ...s, fade_in_ms: v }))}
              min={-1}
              max={10000}
              step={100}
              tooltip={dict.settingsCrossfade.fadeInOverrideTip}
            />

            <SliderField
              label={dict.settingsCrossfade.fadeOutOverride}
              value={fileTypeOverrides.fade_out_ms ?? -1}
              onChange={(v) => setFileTypeOverrides((s) => ({ ...s, fade_out_ms: v }))}
              min={-1}
              max={10000}
              step={100}
              tooltip={dict.settingsCrossfade.fadeOutOverrideTip}
            />

            <SliderField
              label={dict.settingsCrossfade.mixPointOverride}
              value={fileTypeOverrides.mix_point_ms ?? -1}
              onChange={(v) => setFileTypeOverrides((s) => ({ ...s, mix_point_ms: v }))}
              min={-1}
              max={10000}
              step={100}
              tooltip={dict.settingsCrossfade.mixPointOverrideTip}
            />

            <CheckboxField
              label={dict.settingsCrossfade.overridePrevMix}
              checked={fileTypeOverrides.override_previous_mix ?? false}
              onChange={(v) => setFileTypeOverrides((s) => ({ ...s, override_previous_mix: v }))}
              tooltip={dict.settingsCrossfade.overridePrevMixTip}
            />
          </div>
        )}
      </div>

      {/* ─── Auto Intro (Sweeper Overlay on intro_ms) ─── */}
      <SectionHeader
        title={dict.settingsCrossfade.autoIntroTitle}
        description={dict.settingsCrossfade.autoIntroDesc}
      />
      <div data-testid="auto-intro-section" className="px-4 py-3 space-y-3">
        <CheckboxField
          label={dict.settingsCrossfade.autoIntroEnable}
          checked={autoIntro.enabled}
          onChange={(v) => setAutoIntro((s) => ({ ...s, enabled: v }))}
        />
        <div className="grid grid-cols-2 gap-2 text-xs">
          <div>
            <label className="block text-studio-text-dim mb-1">{dict.settingsCrossfade.autoIntroCategory}</label>
            <input
              type="text"
              value={autoIntro.sweeper_category}
              onChange={(e) => setAutoIntro((s) => ({ ...s, sweeper_category: e.target.value }))}
              className="w-full px-2 py-1.5 rounded bg-studio-surface-2 border border-studio-border text-studio-text"
            />
          </div>
          <div>
            <label className="block text-studio-text-dim mb-1">{dict.settingsCrossfade.autoIntroDuck}</label>
            <input
              type="number"
              min={0}
              max={1}
              step={0.05}
              value={autoIntro.duck_volume}
              onChange={(e) => setAutoIntro((s) => ({ ...s, duck_volume: parseFloat(e.target.value) || 0.35 }))}
              className="w-full px-2 py-1.5 rounded bg-studio-surface-2 border border-studio-border text-studio-text"
            />
          </div>
          <div>
            <label className="block text-studio-text-dim mb-1">{dict.settingsCrossfade.autoIntroMinIntro}</label>
            <input
              type="number"
              min={500}
              max={60000}
              step={500}
              value={autoIntro.min_intro_ms}
              onChange={(e) => setAutoIntro((s) => ({ ...s, min_intro_ms: parseInt(e.target.value, 10) || 3000 }))}
              className="w-full px-2 py-1.5 rounded bg-studio-surface-2 border border-studio-border text-studio-text"
            />
          </div>
          <div>
            <label className="block text-studio-text-dim mb-1">{dict.settingsCrossfade.autoIntroMargin}</label>
            <input
              type="number"
              min={0}
              max={2000}
              step={50}
              value={autoIntro.safety_margin_ms}
              onChange={(e) => setAutoIntro((s) => ({ ...s, safety_margin_ms: parseInt(e.target.value, 10) || 200 }))}
              className="w-full px-2 py-1.5 rounded bg-studio-surface-2 border border-studio-border text-studio-text"
            />
          </div>
        </div>
      </div>

      {/* ─── Info Section ─── */}
      <SectionHeader
        title={dict.settingsCrossfade.aboutTitle}
        description={dict.settingsCrossfade.aboutDesc}
      />

      <div className="px-4 py-3 space-y-2">
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">{dict.settingsCrossfade.aboutImportantLabel}</strong> {dict.settingsCrossfade.aboutImportantBody}
        </p>
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          {dict.settingsCrossfade.aboutDetailBefore} <strong className="text-studio-text-dim">{dict.settingsCrossfade.aboutDetailTrigger}</strong> {dict.settingsCrossfade.aboutDetailMid}{' '}
          <strong className="text-studio-text-dim">{dict.settingsCrossfade.aboutDetailMixPoint}</strong> {dict.settingsCrossfade.aboutDetailAfter}
        </p>

        <SettingsSyncBar
          saving={saving}
          saved={saved}
          onRestoreDefaults={handleRestoreDefaults}
        />
      </div>
    </div>
  );
}
