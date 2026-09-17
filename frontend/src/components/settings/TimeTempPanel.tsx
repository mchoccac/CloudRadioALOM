'use client';

import { useState, useEffect, useCallback } from 'react';
import { Clock, Mic, Play, Loader2, CheckCircle2, AlertCircle, Eye, EyeOff, Download, Trash2, Check, Search } from 'lucide-react';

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
      else { const data = await res.json(); alert(`Error installing voice: ${data.detail || 'Unknown error'}`); }
    } catch (err) { console.error('[TimeTemp] Failed to install voice:', err); alert('Network error installing voice'); }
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
    finally { setLoading(false); }
  }, []);

  useEffect(() => { fetchConfig(); fetchVoices(); }, [fetchConfig, fetchVoices]);

  useEffect(() => { if (config?.tts_voice) setActiveVoice(config.tts_voice); }, [config?.tts_voice]);

  // Save settings
  const handleSave = async () => {
    if (saving) return;
    setSaving(true); setSaved(false);
    try {
      const payload: Record<string, unknown> = {
        enabled, openweather_api_key: apiKey, city_name: cityName, lat, lon,
        template, template_translation: templateTranslation,
        ducking_level: duckingLevel, fade_duration_ms: fadeDurationMs,
        bed_filepath: bedFilepath, bed_volume: bedVolume,
      };
      const res = await fetch(`${API_BASE}/api/tts/config`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const updated = await res.json();
      setConfig(updated); setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) { console.error('[TimeTemp] Failed to save settings:', err); alert('Error saving settings'); }
    finally { setSaving(false); }
  };

  // Use a predefined phrase
  const handleUsePhrase = (phrase: typeof PREDEFINED_PHRASES[0]) => {
    setTemplate(phrase.template);
    setTemplateTranslation(phrase.translation);
    setActiveTab('settings');
  };

  // Trigger announcement
  // Reset all fields to defaults
  const handleResetDefaults = () => {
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
      <SectionHeader title="Time & Temperature Announcer" description="Automatically announce the current time and weather using Text-to-Speech" />

      {/* ─── Tab Switcher ─── */}
      <div className="flex items-center gap-2 px-3 pt-2 shrink-0 border-b border-studio-border/30">
        <button onClick={() => setActiveTab('settings')}
          className={`flex items-center gap-2 text-[11px] font-semibold px-3 py-1.5 rounded-t-lg transition-all ${
            activeTab === 'settings'
              ? 'bg-studio-surface text-indigo-400 shadow-[inset_0_-2px_0_#818CF8]'
              : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-white hover:bg-studio-surface'
          }`}>⚙️ ANNOUNCER SETTINGS</button>
        <button onClick={() => setActiveTab('voices')}
          className={`flex items-center gap-2 text-[11px] font-semibold px-3 py-1.5 rounded-t-lg transition-all ${
            activeTab === 'voices'
              ? 'bg-studio-surface text-amber-400 shadow-[inset_0_-2px_0_#FBBF24]'
              : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-white hover:bg-studio-surface'
          }`}>🗣️ TTS VOICE SELECTION</button>
        <button onClick={() => setActiveTab('phrases')}
          className={`flex items-center gap-2 text-[11px] font-semibold px-3 py-1.5 rounded-t-lg transition-all ${
            activeTab === 'phrases'
              ? 'bg-studio-surface text-emerald-400 shadow-[inset_0_-2px_0_#34D399]'
              : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-white hover:bg-studio-surface'
          }`}>🏗️ PHRASE BUILDERS</button>
      </div>

      {/* ─── Tab Content ─── */}
      <div className="flex-1 min-h-0">

        {/* ════════════════════════════════════════════════════════════════
            SETTINGS TAB
            ════════════════════════════════════════════════════════════════ */}
        <div className={activeTab !== 'settings' ? 'hidden' : ''}>
          <div className="p-4 space-y-4">
            <ToggleField label="Enable Time & Temp Announcer" checked={enabled} onChange={setEnabled}
              description="When enabled, scheduled announcements will be played on air" />

            {enabled && (<>
              {/* API Key */}
              <div className="space-y-1.5 pt-2 border-t border-studio-border/30">
                <label className="text-xs font-semibold text-studio-accent">OpenWeatherMap API Key</label>
                <div className="relative">
                  <input type={showApiKey ? 'text' : 'password'} value={apiKey} onChange={(e) => setApiKey(e.target.value)}
                    placeholder="Enter your API key..."
                    className="w-full px-3 py-2 pr-10 text-xs rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent font-mono" />
                  <button onClick={() => setShowApiKey(!showApiKey)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-studio-text-dim hover:text-studio-text transition-colors" tabIndex={-1}>
                    {showApiKey ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                  </button>
                </div>
                <p className="text-[10px] text-studio-text-dim/60">
                  Get a free API key at <a href="https://openweathermap.org/api" target="_blank" rel="noopener noreferrer" className="text-studio-accent hover:underline">openweathermap.org</a>
                </p>
              </div>

              {/* Location */}
              <div className="space-y-2 pt-2 border-t border-studio-border/30">
                <label className="text-xs font-semibold text-studio-accent">📍 Location</label>
                <div className="grid grid-cols-3 gap-2">
                  <div className="col-span-3">
                    <label className="text-[9px] text-studio-text-dim/60 block mb-0.5">City Name</label>
                    <input type="text" value={cityName} onChange={(e) => setCityName(e.target.value)} placeholder="Cobán"
                      className="w-full px-2.5 py-1.5 text-[10px] rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent" />
                  </div>
                  <div>
                    <label className="text-[9px] text-studio-text-dim/60 block mb-0.5">Latitude</label>
                    <input type="number" step="0.01" value={lat} onChange={(e) => setLat(parseFloat(e.target.value) || 0)} placeholder="15.47"
                      className="w-full px-2.5 py-1.5 text-[10px] rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent font-mono" />
                  </div>
                  <div>
                    <label className="text-[9px] text-studio-text-dim/60 block mb-0.5">Longitude</label>
                    <input type="number" step="0.01" value={lon} onChange={(e) => setLon(parseFloat(e.target.value) || 0)} placeholder="-90.37"
                      className="w-full px-2.5 py-1.5 text-[10px] rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent font-mono" />
                  </div>
                </div>
                <p className="text-[9px] text-studio-text-dim/50">Coordinates for weather lookup. Default: Cobán, Alta Verapaz, Guatemala (15.47, -90.37)</p>
              </div>

              {/* Phrase Template */}
              <div className="pt-2 border-t border-studio-border/30">
                <label className="text-xs font-semibold text-studio-accent">📝 Phrase Template (English)</label>
                <p className="text-[10px] text-studio-text-dim/60 mb-2">
                  Customize the announcement phrase using placeholders:
                  <code className="text-studio-accent text-[9px] mx-1">%H%</code>hour,
                  <code className="text-studio-accent text-[9px] mx-1">%M%</code>minute,
                  <code className="text-studio-accent text-[9px] mx-1">%T%</code>temperature °C
                </p>
                <textarea value={template} onChange={(e) => setTemplate(e.target.value)} rows={2}
                  className="w-full px-2.5 py-1.5 text-[10px] rounded font-mono bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 resize-y focus:outline-none focus:border-studio-accent"
                  placeholder="It is %H%:%M% and the temperature is %T% degrees" />
                <p className="text-[10px] text-studio-text-dim/50 mt-1">
                  English template. Use the <strong>PHRASE BUILDERS</strong> tab for predefined options.
                </p>
              </div>

              {/* Template Translation */}
              <div className="pt-2 border-t border-studio-border/30">
                <label className="text-xs font-semibold text-studio-accent">🌐 Translation (optional)</label>
                <p className="text-[10px] text-studio-text-dim/60 mb-2">
                  If empty, the English template will be used. Otherwise, this translation is spoken.
                </p>
                <textarea value={templateTranslation} onChange={(e) => setTemplateTranslation(e.target.value)} rows={2}
                  className="w-full px-2.5 py-1.5 text-[10px] rounded font-mono bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 resize-y focus:outline-none focus:border-studio-accent"
                  placeholder="Son las %H%:%M% y la temperatura es %T% grados" />
                <p className="text-[10px] text-studio-text-dim/50 mt-1">
                  Example: <code className="text-studio-accent text-[9px]">Son las %H%:%M% y la temperatura es %T% grados</code>
                </p>
              </div>

              {/* Ducking Level */}
              <div className="pt-2 border-t border-studio-border/30">
                <SliderField label="Ducking Level" value={duckingLevel} onChange={setDuckingLevel} min={0.1} max={1.0} step={0.05}
                  displayValue={`${(duckingLevel * 100).toFixed(0)}%`}
                  tooltip="How much the main track volume drops during the announcement. 100% = complete silence" />
                <p className="text-[10px] text-studio-text-dim/60 mt-1">Controls how much the music volume drops while the TTS announcement is playing.</p>
              </div>

              {/* Fade Duration */}
              <div className="pt-2 border-t border-studio-border/30">
                <SliderField label="Fade Duration" value={fadeDurationMs} onChange={setFadeDurationMs} min={50} max={2000} step={50} unit="ms"
                  tooltip="Duration of the volume fade-in and fade-out when the announcement starts/ends" />
                <p className="text-[10px] text-studio-text-dim/60 mt-1">Duration of the smooth volume transition when the announcement starts and ends.</p>
              </div>

              {/* Bed Volume */}
              <div className="pt-2 border-t border-studio-border/30">
                <SliderField label="Background Music (Bed) Volume" value={bedVolume} onChange={setBedVolume} min={0.0} max={1.0} step={0.05}
                  displayValue={`${(bedVolume * 100).toFixed(0)}%`}
                  tooltip="Volume level of the background music bed that plays underneath the TTS voice" />
                <p className="text-[10px] text-studio-text-dim/60 mt-1">Volume of the background music that plays underneath the voice announcement.</p>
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
                <span className="text-[10px] text-studio-text-dim">Active: <strong className="text-studio-text">{config.tts_voice}</strong></span>
              </div>
            )}

            {voicesLoading ? (
              <div className="flex items-center justify-center py-8"><Loader2 className="w-5 h-5 animate-spin text-studio-text-dim" /></div>
            ) : voices ? (
              <div className="space-y-3">
                <div className="relative">
                  <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3 h-3 text-studio-text-dim/50" />
                  <input type="text" value={voiceSearch} onChange={(e) => setVoiceSearch(e.target.value)} placeholder="Search voices..."
                    className="w-full pl-7 pr-3 py-1.5 text-[10px] rounded bg-studio-surface-2 border border-studio-border text-studio-text placeholder:text-studio-text-dim/30 focus:outline-none focus:border-studio-accent" />
                </div>

                {voices.installed.length > 0 && (
                  <div>
                    <h4 className="text-[10px] font-bold text-studio-text-dim uppercase tracking-wider mb-1.5 flex items-center gap-1">
                      <Check className="w-3 h-3 text-green-400" /> Installed ({voices.installed.length})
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
                                  <span className="text-[9px] text-green-400 font-medium flex items-center gap-0.5"><Check className="w-2.5 h-2.5" /> Active</span>
                                ) : (
                                  <button onClick={() => handleSelectVoice(v.voice)}
                                    className="px-2 py-0.5 text-[9px] rounded bg-studio-accent/20 text-studio-accent hover:bg-studio-accent/30 transition-colors">Select</button>
                                )}
                                <button onClick={() => handleDeleteVoice(v.voice)}
                                  className="p-1 rounded text-studio-text-dim/50 hover:text-red-400 hover:bg-red-500/10 transition-colors" title="Delete voice">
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
                      <Download className="w-3 h-3 text-amber-400" /> Available ({voices.available.length})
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
                                  {downloading === v.voice ? <><Loader2 className="w-2.5 h-2.5 animate-spin" /> Downloading...</> : <><Download className="w-2.5 h-2.5" /> Install</>}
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
                  <div className="text-center py-4"><p className="text-[10px] text-studio-text-dim/50">No voices found</p></div>
                )}
              </div>
            ) : (
              <div className="text-center py-4">
                <p className="text-[10px] text-red-400/70">Failed to load voices</p>
                <button onClick={() => { setVoicesLoading(true); fetchVoices(); }}
                  className="text-[9px] text-studio-accent hover:underline mt-1">Retry</button>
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
              Select a predefined phrase template. The English template and its Spanish translation
              will be applied automatically. You can then customize them in the SETTINGS tab.
            </p>
            <div className="space-y-2">
              {PREDEFINED_PHRASES.map((phrase) => (
                <div key={phrase.id}
                  className="px-3 py-2 rounded bg-studio-surface-2/30 border border-studio-border/30 hover:border-studio-accent/50 transition-colors cursor-pointer"
                  onClick={() => handleUsePhrase(phrase)}>
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-semibold text-studio-text-dim">{phrase.description}</span>
                    <button onClick={(e) => { e.stopPropagation(); handleUsePhrase(phrase); }}
                      className="px-2 py-0.5 text-[9px] rounded bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 hover:bg-emerald-500/30 transition-colors">
                      Use
                    </button>
                  </div>
                  <p className="text-[9px] text-studio-text-dim/70 font-mono mb-0.5">EN: {phrase.template}</p>
                  <p className="text-[9px] text-studio-accent/80 font-mono">ES: {phrase.translation}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* ─── Bottom Actions Row ─── */}
      <div className="grid grid-cols-3 gap-3 px-4 py-3 border-t border-studio-border/30">
        <button onClick={handleSave} disabled={saving}
          className="flex items-center justify-center gap-2 px-4 py-2.5 text-xs font-medium rounded bg-studio-accent text-white hover:bg-studio-accent/90 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
          {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : saved ? <Check className="w-3.5 h-3.5" /> : <span>💾</span>}
          {saving ? 'Saving...' : saved ? 'Saved!' : 'Save Settings'}
        </button>
        <button onClick={handleResetDefaults}
          className="flex items-center justify-center gap-2 px-4 py-2.5 text-xs font-medium rounded bg-studio-surface-2 text-studio-text-dim border border-studio-border hover:bg-studio-surface-2/80 hover:text-studio-text transition-colors">
          <span className="text-sm">&#x21BA;</span>
          Reset to Defaults
        </button>
        <button onClick={handleTrigger} disabled={triggering || !enabled}
          className="flex items-center justify-center gap-2 px-4 py-2.5 text-xs font-semibold rounded transition-all duration-200 bg-amber-500/20 text-amber-400 border border-amber-500/30 hover:bg-amber-500/30 hover:border-amber-500/50 disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:bg-amber-500/20 disabled:hover:border-amber-500/30">
          {triggering ? <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Generating...</>
            : triggerResult === 'success' ? <><CheckCircle2 className="w-3.5 h-3.5 text-green-400" /> {triggerMessage || '✓ Triggered!'}</>
            : triggerResult === 'error' ? <><AlertCircle className="w-3.5 h-3.5 text-red-400" /> {triggerMessage || 'Failed'}</>
            : <><Mic className="w-3.5 h-3.5" /><Play className="w-3 h-3" /> Manual Test</>}
        </button>
      </div>

      {!enabled && (
        <div className="px-4 pb-2">
          <p className="text-[9px] text-amber-400/70 text-center">Enable the announcer above to use the manual test feature.</p>
        </div>
      )}

      <SectionHeader title="How It Works" description="Understanding the Time & Temperature announcement system" />
      <div className="px-4 py-3 space-y-2">
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">Data flow:</strong> The system reads the current time from the server
          and fetches the current temperature from OpenWeatherMap. The phrase is built from your custom template
          (English) or its translation (Spanish) and synthesized into speech using the local Piper TTS engine.
        </p>
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">Audio pipeline:</strong> When triggered, the main track volume is
          smoothly reduced (ducking), a background music bed starts playing, and the TTS voice is layered on top.
          After the announcement, the main track volume is restored with a smooth fade.
        </p>
        <p className="text-[10px] text-studio-text-dim/70 leading-relaxed">
          <strong className="text-studio-text-dim">Scheduling:</strong> You can schedule automatic announcements using
          the Scheduler panel with action type <code className="text-studio-accent text-[9px]">say_time_temp</code>.
        </p>
      </div>
    </div>
  );
}
