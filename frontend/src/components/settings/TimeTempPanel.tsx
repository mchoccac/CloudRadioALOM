'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { Clock, Mic, Play, Loader2, CheckCircle2, AlertCircle, Eye, EyeOff, Download, Trash2, Check, Search } from 'lucide-react';
import { useToast } from '../../lib/ToastContext';
import { useI18n } from '../../lib/I18nContext';
import { SettingsSyncBar } from './SettingsSyncBar';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// ─── Types ─────────────────────────────────────────────────────────────

interface TimeTempConfig {
  id: string;
  enabled: boolean;
  openweather_api_key: string;
  city_name: string;
  lat: number;
  lon: number;
  units: string;
  lang: string;
  template: string;
  template_translation: string;
  tts_voice: string;
  tts_speed: number;
  tts_noise_scale: number;
  tts_noise_w: number;
  tts_length_scale: number;
  bed_filepath: string | null;
  bed_volume: number;
  ducking_level: number;
  fade_duration_ms: number;
  created_at: string;
  updated_at: string;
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

// ─── Slider Field ──────────────────────────────────────────────────────

function SliderField({
  label, value, onChange, min = 0, max = 1, step = 0.05, unit = '', displayValue, tooltip,
}: {
  label: string; value: number; onChange: (v: number) => void; min?: number; max?: number;
  step?: number; unit?: string; displayValue?: string; tooltip?: string;
}) {
  return (
    <div className="group">
      <div className="flex items-center justify-between mb-1">
        <label className="text-xs text-studio-text-dim flex items-center gap-1">
          {label}
          {tooltip && (
            <span className="text-[9px] text-studio-text-dim/50 cursor-help hidden group-hover:inline" title={tooltip}>ⓘ</span>
          )}
        </label>
        <div className="flex items-center gap-1">
          <input type="text" inputMode="decimal" value={displayValue ?? value}
            onChange={(e) => { const v = parseFloat(e.target.value); if (!isNaN(v)) onChange(Math.max(min, Math.min(max, v))); }}
            className="w-16 px-2 py-1 text-[10px] font-mono text-right rounded bg-studio-surface-2 border border-studio-border text-studio-text focus:outline-none focus:border-studio-accent" />
          {unit && <span className="text-[10px] text-studio-text-dim w-5">{unit}</span>}
        </div>
      </div>
      <input type="range" min={min} max={max} step={step} value={value}
        onChange={(e) => onChange(parseFloat(e.target.value))}
        className="w-full h-1.5 rounded-full appearance-none cursor-pointer bg-studio-surface-2 accent-studio-accent
          [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-3.5 [&::-webkit-slider-thumb]:h-3.5
          [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-studio-accent [&::-webkit-slider-thumb]:shadow-lg
          [&::-webkit-slider-thumb]:cursor-pointer [&::-webkit-slider-thumb]:transition-transform [&::-webkit-slider-thumb]:hover:scale-125" />
    </div>
  );
}

// ─── Toggle Switch ─────────────────────────────────────────────────────

function ToggleField({ label, checked, onChange, description }: {
  label: string; checked: boolean; onChange: (v: boolean) => void; description?: string;
}) {
  return (
    <div className="flex items-center justify-between">
      <div>
        <label className="text-xs text-studio-text-dim font-medium">{label}</label>
        {description && <p className="text-[10px] text-studio-text-dim/60 mt-0.5">{description}</p>}
      </div>
      <label className="relative inline-flex items-center cursor-pointer">
        <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="sr-only peer" />
        <div className="w-9 h-5 rounded-full peer bg-studio-surface-2 border border-studio-border
          peer-checked:bg-studio-accent peer-checked:border-studio-accent
          after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full
          after:h-4 after:w-4 after:transition-all peer-checked:after:translate-x-full" />
      </label>
    </div>
  );
}

// ─── Predefined Phrases ────────────────────────────────────────────────

const PREDEFINED_PHRASES = [
  { id: 1, template: "It is %H%:%M% and the temperature is %T% degrees", translation: "Son las %H%:%M% y la temperatura es %T% grados", description: "Full format" },
  { id: 2, template: "Right now it's %H%:%M% with a temperature of %T%°C", translation: "En este momento son las %H%:%M% con %T%°C", description: "Formal variant" },
  { id: 3, template: "Good morning! The time is %H%:%M% and it's %T%°C outside", translation: "¡Buenos días! Son las %H%:%M% y estamos a %T%°C", description: "With greeting" },
  { id: 4, template: "Attention please! The current time is %H%:%M%. Temperature: %T% degrees", translation: "¡Atención! La hora actual es %H%:%M%. Temperatura: %T% grados", description: "Formal announcement" },
  { id: 5, template: "%H%:%M%, %T% degrees. Have a great day!", translation: "%H%:%M%, %T% grados. ¡Que tenga un excelente día!", description: "Short + farewell" },
];

// ─── Main TimeTempPanel ────────────────────────────────────────────────

interface TimeTempPanelProps { onClose: () => void; }

export function TimeTempPanel({ onClose }: TimeTempPanelProps) {
  const { toast } = useToast();
  const { dict, t } = useI18n();
  const [config, setConfig] = useState<TimeTempConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [showApiKey, setShowApiKey] = useState(false);
  const [activeTab, setActiveTab] = useState<'settings' | 'voices' | 'phrases'>('settings');

  const [triggering, setTriggering] = useState(false);
  const [triggerResult, setTriggerResult] = useState<'idle' | 'success' | 'error'>('idle');
  const [triggerMessage, setTriggerMessage] = useState('');

  const [enabled, setEnabled] = useState(false);
  const [apiKey, setApiKey] = useState('');
  const [cityName, setCityName] = useState('Cobán');
  const [lat, setLat] = useState(15.47);
  const [lon, setLon] = useState(-90.37);
  const [template, setTemplate] = useState('It is %H%:%M% and the temperature is %T% degrees');
  const [templateTranslation, setTemplateTranslation] = useState('Son las %H%:%M% y la temperatura es %T% grados');
  const [duckingLevel, setDuckingLevel] = useState(0.2);
  const [fadeDurationMs, setFadeDurationMs] = useState(200);
  const [bedFilepath, setBedFilepath] = useState<string | null>(null);
  const [bedVolume, setBedVolume] = useState(0.3);
  const loadedRef = useRef(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // ─── Voice Manager State ─────────────────────────────────────────────
  interface VoiceInfo { voice: string; language: string; speaker: string; quality: string; size_mb: number; installed: boolean; }
  const [voices, setVoices] = useState<{ installed: VoiceInfo[]; available: VoiceInfo[] } | null>(null);
  const [voicesLoading, setVoicesLoading] = useState(true);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [voiceSearch, setVoiceSearch] = useState('');
  const [activeVoice, setActiveVoice] = useState('');

  const fetchVoices = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/tts/voices`);
      if (res.ok) setVoices(await res.json());
    } catch (err) { console.error('[TimeTemp] Failed to fetch voices:', err); }
    finally { setVoicesLoading(false); }
  }, []);

  const handleInstallVoice = async (voiceName: string) => {
    setDownloading(voiceName);
    try {
      const res = await fetch(`${API_BASE}/api/tts/voices/install?voice=${encodeURIComponent(voiceName)}`, { method: 'POST' });
      if (res.ok) { await fetchVoices(); }
      else { const data = await res.json(); toast({ type: 'error', message: `Error installing voice: ${data.detail || 'Unknown error'}` }); }
    } catch (err) { console.error('[TimeTemp] Failed to install voice:', err); toast({ type: 'error', message: 'Network error installing voice' }); }
    finally { setDownloading(null); }
  };

  const handleDeleteVoice = async (voiceName: string) => {
    try {
      const res = await fetch(`${API_BASE}/api/tts/voices/${encodeURIComponent(voiceName)}`, { method: 'DELETE' });
      if (res.ok) { if (activeVoice === voiceName) setActiveVoice(''); await fetchVoices(); }
    } catch (err) { console.error('[TimeTemp] Failed to delete voice:', err); }
  };

  const handleSelectVoice = async (voiceName: string) => {
    try {
      const res = await fetch(`${API_BASE}/api/tts/config`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tts_voice: voiceName }),
      });
      if (res.ok) { setActiveVoice(voiceName); const updated = await res.json(); setConfig(updated); }
    } catch (err) { console.error('[TimeTemp] Failed to select voice:', err); }
  };

  const getLanguageFlag = (language: string): string => {
    const flags: Record<string, string> = {
      'Español': '🇪🇸', 'Inglés': '🇺🇸', 'Francés': '🇫🇷', 'Alemán': '🇩🇪', 'Portugués': '🇧🇷',
      'Italiano': '🇮🇹', 'Neerlandés': '🇳🇱', 'Ruso': '🇷🇺', 'Japonés': '🇯🇵', 'Chino': '🇨🇳',
      'Coreano': '🇰🇷', 'Árabe': '🇯🇴', 'Vietnamita': '🇻🇳', 'Turco': '🇹🇷', 'Sueco': '🇸🇪',
      'Noruego': '🇳🇴', 'Danés': '🇩🇰', 'Finlandés': '🇫🇮', 'Polaco': '🇵🇱', 'Checo': '🇨🇿',
      'Húngaro': '🇭🇺', 'Rumano': '🇷🇴', 'Ucraniano': '🇺🇦', 'Griego': '🇬🇷', 'Búlgaro': '🇧🇬',
      'Serbio': '🇷🇸', 'Georgiano': '🇬🇪', 'Nepalí': '🇳🇵', 'Swahili': '🇰🇪',
    };
    for (const [key, flag] of Object.entries(flags)) { if (language.startsWith(key)) return flag; }
    return '🌐';
  };

  const getQualityBadge = (quality: string) => {
    const colors: Record<string, string> = {
      'baja': 'bg-green-500/20 text-green-400 border-green-500/30',
      'media': 'bg-amber-500/20 text-amber-400 border-amber-500/30',
      'alta': 'bg-red-500/20 text-red-400 border-red-500/30',
    };
    const labels: Record<string, string> = { 'baja': 'baja', 'media': 'media', 'alta': 'alta' };
    const c = colors[quality] || 'bg-studio-surface-2 text-studio-text-dim border-studio-border';
    return <span className={`text-[9px] px-1.5 py-0.5 rounded border ${c}`}>{labels[quality] || quality}</span>;
  };

  // Fetch config
  const fetchConfig = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/tts/config`);
      if (res.ok) {
        const data: TimeTempConfig = await res.json();
        setConfig(data);
        setEnabled(data.enabled);
        setApiKey(data.openweather_api_key);
        setCityName(data.city_name);
        setLat(data.lat);
        setLon(data.lon);
        setTemplate(data.template || 'It is %H%:%M% and the temperature is %T% degrees');
        setTemplateTranslation(data.template_translation || '');
        setDuckingLevel(data.ducking_level);
        setFadeDurationMs(data.fade_duration_ms);
        setBedFilepath(data.bed_filepath);
        setBedVolume(data.bed_volume);
      }
    } catch (err) { console.error('[TimeTemp] Failed to fetch config:', err); }
    finally { loadedRef.current = true; setLoading(false); }
  }, []);

  useEffect(() => { fetchConfig(); fetchVoices(); }, [fetchConfig, fetchVoices]);

  useEffect(() => { if (config?.tts_voice) setActiveVoice(config.tts_voice); }, [config?.tts_voice]);

  // Real-time auto-save
  const persistConfig = useCallback(async (payload: Record<string, unknown>) => {
    setSaving(true); setSaved(false);
    try {
      const res = await fetch(`${API_BASE}/api/tts/config`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const updated = await res.json();
      setConfig(updated); setSaved(true);
      setTimeout(() => setSaved(false), 1800);
    } catch (err) { console.error('[TimeTemp] Failed to save settings:', err); toast({ type: 'error', message: 'Error saving settings' }); }
    finally { setSaving(false); }
  }, [toast]);

  useEffect(() => {
    if (!loadedRef.current) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      persistConfig({
        enabled, openweather_api_key: apiKey, city_name: cityName, lat, lon,
        template, template_translation: templateTranslation,
        ducking_level: duckingLevel, fade_duration_ms: fadeDurationMs,
        bed_filepath: bedFilepath, bed_volume: bedVolume,
      });
    }, 400);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [
    enabled, apiKey, cityName, lat, lon, template, templateTranslation,
    duckingLevel, fadeDurationMs, bedFilepath, bedVolume, persistConfig,
  ]);

  // Use a predefined phrase
  const handleUsePhrase = (phrase: typeof PREDEFINED_PHRASES[0]) => {
    setTemplate(phrase.template);
    setTemplateTranslation(phrase.translation);
    setActiveTab('settings');
  };

  // Reset all fields to defaults and persist immediately
  const handleResetDefaults = async () => {
    setEnabled(true);
    setApiKey("");
    setCityName("Cobán");
    setLat(15.47);
    setLon(-90.37);
    setTemplate("It is %H%:%M% and the temperature is %T% degrees");
    setTemplateTranslation("Son las %H%:%M% y la temperatura es %T% grados");
    setDuckingLevel(0.2);
    setFadeDurationMs(200);
    setBedFilepath(null);
    setBedVolume(0.3);
    await persistConfig({
      enabled: true, openweather_api_key: "", city_name: "Cobán", lat: 15.47, lon: -90.37,
      template: "It is %H%:%M% and the temperature is %T% degrees",
      template_translation: "Son las %H%:%M% y la temperatura es %T% grados",
      ducking_level: 0.2, fade_duration_ms: 200, bed_filepath: null, bed_volume: 0.3,
    });
  };


  const handleTrigger = async () => {
    if (triggering) return;
    setTriggering(true); setTriggerResult('idle'); setTriggerMessage('');
    try {
      const res = await fetch(`${API_BASE}/api/tts/trigger`, { method: 'POST' });
      const data = await res.json();
      if (data.success) { setTriggerResult('success'); setTriggerMessage(data.message || 'Announcement triggered successfully!'); }
      else { setTriggerResult('error'); setTriggerMessage(data.message || 'Failed to trigger announcement'); }
    } catch (err) { setTriggerResult('error'); setTriggerMessage('Network error: could not reach the server'); }
    finally { setTriggering(false); }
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
      <SectionHeader title={dict.settingsTimeTemp.headerTitle} description={dict.settingsTimeTemp.headerDesc} />

      {/* ─── Tab Switcher ─── */}
      <div className="flex items-center gap-2 px-3 pt-2 shrink-0 border-b border-studio-border/30">
        <button onClick={() => setActiveTab('settings')}
          className={`flex items-center gap-2 text-[11px] font-semibold px-3 py-1.5 rounded-t-lg transition-all ${
            activeTab === 'settings'
              ? 'bg-studio-surface text-indigo-400 shadow-[inset_0_-2px_0_#818CF8]'
              : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-studio-text hover:bg-studio-surface'
          }`}>⚙️ {dict.settingsTimeTemp.settingsTab.toUpperCase()}</button>
        <button onClick={() => setActiveTab('voices')}
          className={`flex items-center gap-2 text-[11px] font-semibold px-3 py-1.5 rounded-t-lg transition-all ${
            activeTab === 'voices'
              ? 'bg-studio-surface text-amber-400 shadow-[inset_0_-2px_0_#FBBF24]'
              : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-studio-text hover:bg-studio-surface'
          }`}>🗣️ {dict.settingsTimeTemp.voicesTab.toUpperCase()}</button>
        <button onClick={() => setActiveTab('phrases')}
          className={`flex items-center gap-2 text-[11px] font-semibold px-3 py-1.5 rounded-t-lg transition-all ${
            activeTab === 'phrases'
              ? 'bg-studio-surface text-emerald-400 shadow-[inset_0_-2px_0_#34D399]'
              : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-studio-text hover:bg-studio-surface'
          }`}>🏗️ {dict.settingsTimeTemp.phrasesTab.toUpperCase()}</button>
      </div>

      {/* ─── Tab Content ─── */}
      <div className="flex-1 min-h-0">

        {/* ════════════════════════════════════════════════════════════════
            SETTINGS TAB
            ════════════════════════════════════════════════════════════════ */}
        <div className={activeTab !== 'settings' ? 'hidden' : ''}>
          <div className="p-4 space-y-4">
            <ToggleField label={dict.settingsTimeTemp.enableLabel} checked={enabled} onChange={setEnabled}
              description={dict.settingsTimeTemp.enableDesc} />

            {enabled && (<>
              {/* API Key */}
              <div className="space-y-1.5 pt-2 border-t border-studio-border/30">
                <label className="text-xs font-semibold text-studio-accent">{dict.settingsTimeTemp.apiKeyLabel}</label>
                <div className="relative">
                  <input type={showApiKey ? 'text' : 'password'} value={apiKey} onChange={(e) => setApiKey(e.target.value)}
                    placeholder={dict.settingsTimeTemp.apiKeyPlaceholder}
                    className="w-full px-3 py-2 pr-10 text-xs rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent font-mono" />
                  <button onClick={() => setShowApiKey(!showApiKey)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-studio-text-dim hover:text-studio-text transition-colors" tabIndex={-1}>
                    {showApiKey ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                  </button>
                </div>
                <p className="text-[10px] text-studio-text-dim/60">
                  {dict.settingsTimeTemp.apiKeyHelpPrefix} <a href="https://openweathermap.org/api" target="_blank" rel="noopener noreferrer" className="text-studio-accent hover:underline">openweathermap.org</a>
                </p>
              </div>

              {/* Location */}
              <div className="space-y-2 pt-2 border-t border-studio-border/30">
                <label className="text-xs font-semibold text-studio-accent">{dict.settingsTimeTemp.locationLabel}</label>
                <div className="grid grid-cols-3 gap-2">
                  <div className="col-span-3">
                    <label className="text-[9px] text-studio-text-dim/60 block mb-0.5">{dict.settingsTimeTemp.cityName}</label>
                    <input type="text" value={cityName} onChange={(e) => setCityName(e.target.value)} placeholder="Cobán"
                      className="w-full px-2.5 py-1.5 text-[10px] rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent" />
                  </div>
                  <div>
                    <label className="text-[9px] text-studio-text-dim/60 block mb-0.5">{dict.settingsTimeTemp.latitude}</label>
                    <input type="number" step="0.01" value={lat} onChange={(e) => setLat(parseFloat(e.target.value) || 0)} placeholder="15.47"
                      className="w-full px-2.5 py-1.5 text-[10px] rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent font-mono" />
                  </div>
                  <div>
                    <label className="text-[9px] text-studio-text-dim/60 block mb-0.5">{dict.settingsTimeTemp.longitude}</label>
                    <input type="number" step="0.01" value={lon} onChange={(e) => setLon(parseFloat(e.target.value) || 0)} placeholder="-90.37"
                      className="w-full px-2.5 py-1.5 text-[10px] rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent font-mono" />
                  </div>
                </div>
                <p className="text-[9px] text-studio-text-dim/50">{dict.settingsTimeTemp.coordsHelp}</p>
              </div>

              {/* Phrase Template */}
              <div className="pt-2 border-t border-studio-border/30">
                <label className="text-xs font-semibold text-studio-accent">{dict.settingsTimeTemp.templateLabel}</label>
                <p className="text-[10px] text-studio-text-dim/60 mb-2">
                  {dict.settingsTimeTemp.templateHelp}
                  <code className="text-studio-accent text-[9px] mx-1">%H%</code>{dict.settingsTimeTemp.hourUnit},
                  <code className="text-studio-accent text-[9px] mx-1">%M%</code>{dict.settingsTimeTemp.minuteUnit},
                  <code className="text-studio-accent text-[9px] mx-1">%T%</code>{dict.settingsTimeTemp.tempUnit}
                </p>
                <textarea value={template} onChange={(e) => setTemplate(e.target.value)} rows={2}
                  className="w-full px-2.5 py-1.5 text-[10px] rounded font-mono bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 resize-y focus:outline-none focus:border-studio-accent"
                  placeholder="It is %H%:%M% and the temperature is %T% degrees" />
                <p className="text-[10px] text-studio-text-dim/50 mt-1">
                  {dict.settingsTimeTemp.templateHintBefore} <strong>{dict.settingsTimeTemp.phrasesTab.toUpperCase()}</strong> {dict.settingsTimeTemp.templateHintAfter}
                </p>
              </div>

              {/* Template Translation */}
              <div className="pt-2 border-t border-studio-border/30">
                <label className="text-xs font-semibold text-studio-accent">{dict.settingsTimeTemp.translationLabel}</label>
                <p className="text-[10px] text-studio-text-dim/60 mb-2">
                  {dict.settingsTimeTemp.translationDesc}
                </p>
                <textarea value={templateTranslation} onChange={(e) => setTemplateTranslation(e.target.value)} rows={2}
                  className="w-full px-2.5 py-1.5 text-[10px] rounded font-mono bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 resize-y focus:outline-none focus:border-studio-accent"
                  placeholder="Son las %H%:%M% y la temperatura es %T% grados" />
                <p className="text-[10px] text-studio-text-dim/50 mt-1">
                  {dict.settingsTimeTemp.exampleLabel} <code className="text-studio-accent text-[9px]">Son las %H%:%M% y la temperatura es %T% grados</code>
                </p>
              </div>

              {/* Ducking Level */}
              <div className="pt-2 border-t border-studio-border/30">
                <SliderField label={dict.settingsTimeTemp.duckingLabel} value={duckingLevel} onChange={setDuckingLevel} min={0.1} max={1.0} step={0.05}
                  displayValue={`${(duckingLevel * 100).toFixed(0)}%`}
                  tooltip={dict.settingsTimeTemp.duckingTip} />
                <p className="text-[10px] text-studio-text-dim/60 mt-1">{dict.settingsTimeTemp.duckingDesc}</p>
              </div>

              {/* Fade Duration */}
              <div className="pt-2 border-t border-studio-border/30">
                <SliderField label={dict.settingsTimeTemp.fadeLabel} value={fadeDurationMs} onChange={setFadeDurationMs} min={50} max={2000} step={50} unit="ms"
                  tooltip={dict.settingsTimeTemp.fadeTip} />
                <p className="text-[10px] text-studio-text-dim/60 mt-1">{dict.settingsTimeTemp.fadeDesc}</p>
              </div>

              {/* Bed Volume */}
              <div className="pt-2 border-t border-studio-border/30">
                <SliderField label={dict.settingsTimeTemp.bedVolLabel} value={bedVolume} onChange={setBedVolume} min={0.0} max={1.0} step={0.05}
                  displayValue={`${(bedVolume * 100).toFixed(0)}%`}
                  tooltip={dict.settingsTimeTemp.bedVolTip} />
                <p className="text-[10px] text-studio-text-dim/60 mt-1">{dict.settingsTimeTemp.bedVolDesc}</p>
              </div>
            </>)}
          </div>
        </div>

        {/* ════════════════════════════════════════════════════════════════
            VOICES TAB
            ════════════════════════════════════════════════════════════════ */}
        <div className={activeTab !== 'voices' ? 'hidden' : ''}>
          <div className="p-4 space-y-3">
            {config && (
              <div className="flex items-center gap-2 px-3 py-2 rounded bg-studio-surface-2/50 border border-studio-border/50">
                <span className="text-[10px] text-studio-text-dim/70">🎤</span>
                <span className="text-[10px] text-studio-text-dim">{dict.settingsTimeTemp.activeVoicePrefix} <strong className="text-studio-text">{config.tts_voice}</strong></span>
              </div>
            )}

            {voicesLoading ? (
              <div className="flex items-center justify-center py-8"><Loader2 className="w-5 h-5 animate-spin text-studio-text-dim" /></div>
            ) : voices ? (
              <div className="space-y-3">
                <div className="relative">
                  <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3 h-3 text-studio-text-dim/50" />
                  <input type="text" value={voiceSearch} onChange={(e) => setVoiceSearch(e.target.value)} placeholder={dict.settingsTimeTemp.searchVoicesPlaceholder}
                    className="w-full pl-7 pr-3 py-1.5 text-[10px] rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent" />
                </div>

                {voices.installed.length > 0 && (
                  <div>
                    <h4 className="text-[10px] font-bold text-studio-text-dim uppercase tracking-wider mb-1.5 flex items-center gap-1">
                      <Check className="w-3 h-3 text-green-400" /> {t(dict.settingsTimeTemp.installedVoices, { count: voices.installed.length })}
                    </h4>
                    <div className="space-y-1">
                      {voices.installed.filter((v) => !voiceSearch || v.voice.toLowerCase().includes(voiceSearch.toLowerCase()) || v.language.toLowerCase().includes(voiceSearch.toLowerCase()) || v.speaker.toLowerCase().includes(voiceSearch.toLowerCase()))
                        .map((v) => {
                          const isActive = config?.tts_voice === v.voice;
                          return (
                            <div key={v.voice}
                              className={`flex items-center justify-between px-2.5 py-1.5 rounded text-[10px] ${isActive ? 'bg-studio-accent/10 border border-studio-accent/30' : 'bg-studio-surface-2/30 border border-studio-border/30 hover:border-studio-border/60'} transition-colors`}>
                              <div className="flex items-center gap-2 min-w-0 flex-1">
                                <span className="text-xs">{getLanguageFlag(v.language)}</span>
                                <div className="min-w-0">
                                  <span className="text-studio-text font-medium truncate block">{v.speaker}</span>
                                  <span className="text-[9px] text-studio-text-dim/60 truncate block">{v.language}</span>
                                </div>
                                {getQualityBadge(v.quality)}
                                <span className="text-[9px] text-studio-text-dim/50">{v.size_mb}MB</span>
                              </div>
                              <div className="flex items-center gap-1 flex-shrink-0 ml-2">
                                {isActive ? (
                                  <span className="text-[9px] text-green-400 font-medium flex items-center gap-0.5"><Check className="w-2.5 h-2.5" /> {dict.settingsTimeTemp.active}</span>
                                ) : (
                                  <button onClick={() => handleSelectVoice(v.voice)}
                                    className="px-2 py-0.5 text-[9px] rounded bg-studio-accent/20 text-studio-accent hover:bg-studio-accent/30 transition-colors">{dict.settingsTimeTemp.select}</button>
                                )}
                                <button onClick={() => handleDeleteVoice(v.voice)}
                                  className="p-1 rounded text-studio-text-dim/50 hover:text-red-400 hover:bg-red-500/10 transition-colors" title={dict.settingsTimeTemp.deleteVoice}>
                                  <Trash2 className="w-3 h-3" />
                                </button>
                              </div>
                            </div>
                          );
                        })}
                    </div>
                  </div>
                )}

                {voices.available.length > 0 && (
                  <div>
                    <h4 className="text-[10px] font-bold text-studio-text-dim uppercase tracking-wider mb-1.5 flex items-center gap-1">
                      <Download className="w-3 h-3 text-amber-400" /> {t(dict.settingsTimeTemp.available, { count: voices.available.length })}
                    </h4>
                    {(() => {
                      const grouped: Record<string, typeof voices.available> = {};
                      const filtered = voices.available.filter((v) => !voiceSearch || v.voice.toLowerCase().includes(voiceSearch.toLowerCase()) || v.language.toLowerCase().includes(voiceSearch.toLowerCase()) || v.speaker.toLowerCase().includes(voiceSearch.toLowerCase()));
                      for (const v of filtered) { if (!grouped[v.language]) grouped[v.language] = []; grouped[v.language].push(v); }
                      return Object.entries(grouped).map(([language, langVoices]) => (
                        <div key={language} className="mb-2">
                          <h5 className="text-[9px] text-studio-text-dim/70 font-medium mb-1 flex items-center gap-1">{getLanguageFlag(language)} {language}</h5>
                          <div className="space-y-0.5">
                            {langVoices.map((v) => (
                              <div key={v.voice}
                                className="flex items-center justify-between px-2.5 py-1 rounded bg-studio-surface-2/20 border border-studio-border/20 hover:bg-studio-surface-2/40 transition-colors">
                                <div className="flex items-center gap-2 min-w-0 flex-1">
                                  <span className="text-studio-text-dim text-[10px] font-medium truncate">{v.speaker}</span>
                                  {getQualityBadge(v.quality)}
                                  <span className="text-[9px] text-studio-text-dim/50">{v.size_mb}MB</span>
                                </div>
                                <button onClick={() => handleInstallVoice(v.voice)} disabled={downloading === v.voice}
                                  className="flex items-center gap-1 px-2 py-0.5 text-[9px] rounded bg-amber-500/15 text-amber-400 border border-amber-500/20 hover:bg-amber-500/25 hover:border-amber-500/30 disabled:opacity-50 disabled:cursor-wait transition-colors flex-shrink-0 ml-2">
                                  {downloading === v.voice ? <><Loader2 className="w-2.5 h-2.5 animate-spin" /> {dict.settingsTimeTemp.downloading}</> : <><Download className="w-2.5 h-2.5" /> {dict.settingsTimeTemp.install}</>}
                                </button>
                              </div>
                            ))}
                          </div>
                        </div>
                      ));
                    })()}
                  </div>
                )}

                {voices.installed.length === 0 && voices.available.length === 0 && (
                  <div className="text-center py-4"><p className="text-[10px] text-studio-text-dim/50">{dict.settingsTimeTemp.noVoices}</p></div>
                )}
              </div>
            ) : (
              <div className="text-center py-4">
                <p className="text-[10px] text-red-400/70">{dict.settingsTimeTemp.failedVoices}</p>
                <button onClick={() => { setVoicesLoading(true); fetchVoices(); }}
                  className="text-[9px] text-studio-accent hover:underline mt-1">{dict.settingsTimeTemp.retry}</button>
              </div>
            )}
          </div>
        </div>

        {/* ════════════════════════════════════════════════════════════════
            PHRASE BUILDERS TAB
            ════════════════════════════════════════════════════════════════ */}
        <div className={activeTab !== 'phrases' ? 'hidden' : ''}>
          <div className="p-4 space-y-3">
            <p className="text-[10px] text-studio-text-dim/60 mb-2">
              {dict.settingsTimeTemp.phrasesHint}
            </p>
            <div className="space-y-2">
              {PREDEFINED_PHRASES.map((phrase) => {
                const descKey = `phraseDesc${phrase.id}` as keyof typeof dict.settingsTimeTemp;
                const localizedDesc = (dict.settingsTimeTemp[descKey] as string) || phrase.description;
                return (
                <div key={phrase.id}
                  className="px-3 py-2 rounded bg-studio-surface-2/30 border border-studio-border/30 hover:border-studio-accent/50 transition-colors cursor-pointer"
                  onClick={() => handleUsePhrase(phrase)}>
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-semibold text-studio-text-dim">{localizedDesc}</span>
                    <button onClick={(e) => { e.stopPropagation(); handleUsePhrase(phrase); }}
                      className="px-2 py-0.5 text-[9px] rounded bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 hover:bg-emerald-500/30 transition-colors">
                      {dict.settingsTimeTemp.usePhrase}
                    </button>
                  </div>
                  <p className="text-[9px] text-studio-text-dim/70 font-mono mb-0.5">EN: {phrase.template}</p>
                  <p className="text-[9px] text-studio-accent/80 font-mono">ES: {phrase.translation}</p>
                </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* ─── Bottom Actions Row ─── */}
      <div className="px-4 py-3 border-t border-studio-border/30 space-y-2">
        <button onClick={handleTrigger} disabled={triggering || !enabled}
          className="w-full flex items-center justify-center gap-2 px-4 py-2.5 text-xs font-semibold rounded transition-all duration-200 bg-amber-500/20 text-amber-400 border border-amber-500/30 hover:bg-amber-500/30 hover:border-amber-500/50 disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:bg-amber-500/20 disabled:hover:border-amber-500/30">
          {triggering ? <><Loader2 className="w-3.5 h-3.5 animate-spin" /> {dict.settingsTimeTemp.generating}</>
            : triggerResult === 'success' ? <><CheckCircle2 className="w-3.5 h-3.5 text-green-400" /> {triggerMessage || '✓ Triggered!'}</>
            : triggerResult === 'error' ? <><AlertCircle className="w-3.5 h-3.5 text-red-400" /> {triggerMessage || 'Failed'}</>
            : <><Mic className="w-3.5 h-3.5" /><Play className="w-3 h-3" /> {dict.settingsTimeTemp.manualTest}</>}
        </button>

        <SettingsSyncBar
          saving={saving}
          saved={saved}
          onRestoreDefaults={handleResetDefaults}
        />
      </div>

      {!enabled && (
        <div className="px-4 pb-2">
          <p className="text-[9px] text-amber-400/70 text-center">{dict.settingsTimeTemp.enableHint}</p>
        </div>
      )}

      <SectionHeader title={dict.settingsTimeTemp.bulletinTitle} description={dict.settingsTimeTemp.bulletinDesc} />
      <div className="px-4 py-3 space-y-2">
        <button
          type="button"
          onClick={async () => {
            try {
              const res = await fetch(`${API_BASE}/api/tts/bulletin/preview`, { method: 'POST' });
              if (res.ok) {
                const data = await res.json();
                toast({ type: 'info', title: dict.settingsTimeTemp.bulletinToastTitle, message: data.script, durationMs: 9000 });
              }
            } catch {}
          }}
          className="px-3 py-1.5 text-xs font-medium rounded bg-indigo-500/20 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 hover:bg-indigo-500/30"
        >
          {dict.settingsTimeTemp.previewBulletin}
        </button>
      </div>

      <SectionHeader title={dict.settingsTimeTemp.howItWorksTitle} description={dict.settingsTimeTemp.howItWorksDesc} />
      <div className="px-4 py-3 space-y-2">
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">{dict.settingsTimeTemp.howDataFlowTitle}</strong> {dict.settingsTimeTemp.howDataFlowBody}
        </p>
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">{dict.settingsTimeTemp.howAudioPipelineTitle}</strong> {dict.settingsTimeTemp.howAudioPipelineBody}
        </p>
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">{dict.settingsTimeTemp.howSchedulingTitle}</strong> {dict.settingsTimeTemp.howSchedulingBodyPrefix} <code className="text-studio-accent text-[9px]">say_time_temp</code>.
        </p>
      </div>
    </div>
  );
}
