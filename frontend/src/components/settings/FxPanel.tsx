'use client';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useAuth } from '../../lib/AuthContext';
import { useI18n } from '../../lib/I18nContext';

interface EffectParam {
  name: string;
  display_name: string;
  enabled: boolean;
  params: Record<string, number | string | boolean | Record<string, number>>;
}

interface FxPanelProps {
  onClose: () => void;
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const EFFECT_LABELS: Record<string, string> = {
  gain: 'Gain',
  graphic_eq: 'Graphic EQ',
  compressor: 'Compressor',
  multiband_compressor: 'Multiband Broadcast',
  autoamp: 'AutoAmp',
  gap_killer: 'Gap Killer',
};

const EFFECT_ICONS: Record<string, string> = {
  gain: '🔊',
  graphic_eq: '📊',
  compressor: '📉',
  multiband_compressor: '📻',
  autoamp: '🔄',
  gap_killer: '✂️',
};

const BROADCAST_FM_PRESETS = [
  'FM Pop/Hit',
  'Talk/News',
  'Warm Classic',
  'Transparent Broadcast',
];

export function FxPanel({ onClose }: FxPanelProps) {
  const { dict, t } = useI18n();
  const [dspEnabled, setDspEnabled] = useState(true);
  const [effects, setEffects] = useState<EffectParam[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [showResetConfirm, setShowResetConfirm] = useState(false);
  const [liveIndicator, setLiveIndicator] = useState(false);
  const { accessToken } = useAuth();

  // Debounce timers for auto-save
  const debounceTimers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});

  // Auto-save all effects to backend (debounced for sliders)
  const autoSaveEffect = useCallback((index: number, payload: any, immediate = false) => {
    const key = `effect_${index}`;
    if (debounceTimers.current[key]) clearTimeout(debounceTimers.current[key]);
    
    const doSave = async () => {
      try {
        const headers: Record<string, string> = { 'Content-Type': 'application/json' };
        if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;
        
        // Build full config from current effects state
        const fullConfig = effects.map((eff, i) => {
          if (i === index) {
            // Merge the partial payload into this effect
            return {
              name: eff.name,
              display_name: eff.display_name,
              enabled: payload.enabled !== undefined ? payload.enabled : eff.enabled,
              params: { ...eff.params, ...(payload.params || {}) },
            };
          }
          return {
            name: eff.name,
            display_name: eff.display_name,
            enabled: eff.enabled,
            params: { ...eff.params },
          };
        });
        
        await fetch(`${API_BASE}/api/dsp`, {
          method: 'PUT',
          headers,
          body: JSON.stringify(fullConfig),
        });
        setLiveIndicator(true);
        setTimeout(() => setLiveIndicator(false), 100);
      } catch (e) {
        // Silent fail - don't bother user with network errors during live tweaking
      }
    };

    if (immediate) {
      doSave();
    } else {
      debounceTimers.current[key] = setTimeout(doSave, 250);
    }
  }, [effects]);

  // Load FX settings from /api/settings/fx (includes master dsp_enabled + effects)
  const loadFx = useCallback(async () => {
    try {
      setLoading(true);
      const headers: Record<string, string> = {};
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;

      const res = await fetch(`${API_BASE}/api/settings/fx`, { headers });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setDspEnabled(typeof data.dsp_enabled === 'boolean' ? data.dsp_enabled : true);
      setEffects(data.effects || []);
      setError(null);
    } catch (e: any) {
      setError(`Error loading FX: ${e.message}`);
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  const toggleDspMaster = useCallback(async () => {
    const next = !dspEnabled;
    setDspEnabled(next);
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;
      const res = await fetch(`${API_BASE}/api/settings/fx/toggle`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ enabled: next }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
    } catch (e: any) {
      setDspEnabled(!next);
      setError(`Error toggling DSP master: ${e.message}`);
    }
  }, [dspEnabled, accessToken]);

  useEffect(() => {
    loadFx();
  }, [loadFx]);

  // Save all effects
  const saveAll = useCallback(async () => {
    try {
      setSaving(true);
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;

      const res = await fetch(`${API_BASE}/api/dsp`, {
        method: 'PUT',
        headers,
        body: JSON.stringify(effects),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSuccessMsg(dict.settingsFx.savedToast);
      setError(null);
      setTimeout(() => setSuccessMsg(null), 2000);
    } catch (e: any) {
      setError(`Error saving: ${e.message}`);
    } finally {
      setSaving(false);
    }
  }, [effects]);

  // Toggle effect on/off (auto-save INMEDIATO)
  const toggleEffect = useCallback((index: number) => {
    setEffects(prev => {
      const newEnabled = !prev[index].enabled;
      // Auto-save inmediato al backend
      autoSaveEffect(index, { enabled: newEnabled }, true);
      const updated = [...prev];
      updated[index] = { ...updated[index], enabled: newEnabled };
      return updated;
    });
  }, [autoSaveEffect]);

  // Update a parameter for an effect (auto-save con debounce 250ms)
  const updateParam = useCallback((effectIndex: number, paramKey: string, value: number | string | boolean) => {
    setEffects(prev => {
      const updated = [...prev];
      const effect = { ...updated[effectIndex] };
      effect.params = { ...effect.params, [paramKey]: value };
      updated[effectIndex] = effect;
      return updated;
    });
    // Auto-save al backend con debounce
    autoSaveEffect(effectIndex, { params: { [paramKey]: value } });
  }, [autoSaveEffect]);

  // Update a specific EQ band (auto-save con debounce 250ms)
  const updateEqBand = useCallback((bandKey: string, value: number) => {
    setEffects(prev => {
      const updated = [...prev];
      const eqIndex = updated.findIndex(e => e.name === 'graphic_eq');
      if (eqIndex === -1) return prev;
      const effect = { ...updated[eqIndex] };
      const bands = { ...(effect.params.bands as Record<string, number>), [bandKey]: value };
      effect.params = { ...effect.params, bands };
      updated[eqIndex] = effect;
      return updated;
    });
    // Auto-save al backend con debounce
    const eqIndex = effects.findIndex(e => e.name === 'graphic_eq');
    if (eqIndex !== -1) {
      autoSaveEffect(eqIndex, { params: { bands: { ...(effects[eqIndex]?.params.bands as Record<string, number>), [bandKey]: value } } });
    }
  }, [autoSaveEffect, effects]);

  // Reset to defaults - call the /api/settings/fx/reset endpoint
  const resetDefaults = useCallback(async () => {
    try {
      setSaving(true);
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;
      
      const res = await fetch(`${API_BASE}/api/settings/fx/reset`, {
        method: 'POST',
        headers,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      // data.effects contains the fresh defaults
      setDspEnabled(true);
      setEffects(data.effects || []);
      setSuccessMsg(dict.settingsFx.resetDoneToast);
      setError(null);
      setTimeout(() => setSuccessMsg(null), 4000);
    } catch (e: any) {
      setError(`Error resetting: ${e.message}`);
    } finally {
      setSaving(false);
    }
  }, []);

  // Reset a single effect to defaults - call the /api/settings/fx/effect/{index}/reset endpoint
  const resetEffect = useCallback(async (index: number) => {
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;
      
      const res = await fetch(`${API_BASE}/api/settings/fx/effect/${index}/reset`, {
        method: 'POST',
        headers,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      // Update the single effect in state using the response
      setEffects(prev => {
        const updated = [...prev];
        if (data.effect) {
          updated[index] = data.effect;
        }
        return updated;
      });
      const effName = effects[index]?.name;
      const effLabel = (effName && dict.settingsFx.effects[effName as keyof typeof dict.settingsFx.effects]) || EFFECT_LABELS[effName] || 'Effect';
      setSuccessMsg(t(dict.settingsFx.effectResetToast, { name: effLabel }));
      setError(null);
      setTimeout(() => setSuccessMsg(null), 2000);
    } catch (e: any) {
      setError(`Error resetting effect: ${e.message}`);
    }
  }, [effects]);

  // Move effect up/down - reorder locally and save full config
  const moveEffect = useCallback(async (fromIndex: number, direction: 'up' | 'down') => {
    const toIndex = direction === 'up' ? fromIndex - 1 : fromIndex + 1;
    if (toIndex < 0 || toIndex >= effects.length) return;
    
    // Reorder locally
    const newEffects = [...effects];
    const [moved] = newEffects.splice(fromIndex, 1);
    newEffects.splice(toIndex, 0, moved);
    setEffects(newEffects);
    
    // Save full config to backend
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;
      const res = await fetch(`${API_BASE}/api/dsp`, {
        method: 'PUT',
        headers,
        body: JSON.stringify(newEffects),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
    } catch (e: any) {
      setError(`Error moving: ${e.message}`);
    }
  }, [effects]);

  const applyBroadcastPreset = useCallback(async (presetName: string) => {
    try {
      setSaving(true);
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;

      const res = await fetch(`${API_BASE}/api/settings/fx/preset`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ preset: presetName }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setEffects(data.effects || []);
      setSuccessMsg(t(dict.settingsFx.presetAppliedToast, { name: presetName }));
      setError(null);
      setTimeout(() => setSuccessMsg(null), 2000);
    } catch (e: any) {
      setError(`Error applying preset: ${e.message}`);
    } finally {
      setSaving(false);
    }
  }, [accessToken]);

  if (loading) {
    return (
      <div className="p-6 text-center text-studio-text-dim">
        <div className="animate-spin w-6 h-6 border-2 border-studio-accent border-t-transparent rounded-full mx-auto mb-2" />
        {dict.settingsFx.loadingFx}
      </div>
    );
  }

  return (
    <div className="p-4 space-y-4">
      {/* Status messages */}
      {error && (
        <div className="bg-red-500/15 border border-red-500/40 text-red-700 dark:text-red-300 text-xs px-3 py-2 rounded">
          {error}
        </div>
      )}
      {successMsg && (
        <div className="bg-green-500/15 border border-green-500/40 text-emerald-700 dark:text-green-300 text-xs px-3 py-2 rounded">
          {successMsg}
        </div>
      )}

      {/* Master DSP Bypass & Action buttons */}
      <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-studio-surface-2/60 border border-studio-border">
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold text-studio-text">DSP Master</span>
          <span className="text-[10px] text-studio-text-dim">
            {dspEnabled ? 'Active' : 'Bypassed'}
          </span>
        </div>
        <button
          type="button"
          onClick={toggleDspMaster}
          data-testid="fx-master-toggle"
          className={`px-3 py-1 rounded-lg text-xs font-bold uppercase tracking-wider transition-all ${
            dspEnabled
              ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
              : 'bg-studio-surface text-studio-text-dim border border-studio-border'
          }`}
        >
          {dspEnabled ? 'ON' : 'OFF'}
        </button>
      </div>

      {/* Action buttons */}
      <div className="flex gap-2">
        <button
          onClick={saveAll}
          disabled={saving}
          className="flex-1 bg-studio-accent text-white text-xs font-semibold px-4 py-2 rounded hover:bg-studio-accent/80 transition-colors disabled:opacity-50"
        >
          {saving ? dict.settingsFx.saving : dict.settingsFx.saveAll}
        </button>
        <button
          onClick={() => setShowResetConfirm(true)}
          disabled={saving}
          className="bg-studio-surface-2 text-studio-text-dim text-xs px-4 py-2 rounded hover:text-studio-text transition-colors disabled:opacity-50"
        >
          {dict.settingsFx.reset}
        </button>
      </div>

      {/* Broadcast FM Presets */}
      <div className="bg-studio-surface-2/40 border border-studio-border/60 rounded-lg p-2.5 space-y-1.5">
        <div className="text-[11px] font-semibold text-studio-text-dim uppercase tracking-wider">
          {dict.settingsFx.fmPresetsTitle}
        </div>
        <div className="grid grid-cols-2 gap-1.5">
          {BROADCAST_FM_PRESETS.map((presetName) => (
            <button
              key={presetName}
              onClick={() => applyBroadcastPreset(presetName)}
              disabled={saving}
              className="px-2.5 py-1.5 text-xs bg-studio-surface hover:bg-studio-accent/20 hover:text-studio-accent border border-studio-border/50 rounded text-left transition-colors disabled:opacity-50"
            >
              {presetName}
            </button>
          ))}
        </div>
      </div>

      {/* Effects list */}
      <div className="space-y-3">
        {effects.map((effect, index) => (
          <div
            key={effect.name}
            className={`bg-studio-surface-2/50 border rounded-lg overflow-hidden transition-all ${
              effect.enabled ? 'border-studio-border' : 'border-studio-border/30 opacity-60'
            }`}
          >
            {/* Effect header */}
            <div className="flex items-center gap-2 px-3 py-2 bg-studio-surface-2/80">
              <button
                onClick={() => toggleEffect(index)}
                className={`w-7 h-7 rounded flex items-center justify-center text-xs transition-all ${
                  effect.enabled
                    ? 'bg-studio-accent/20 text-studio-accent'
                    : 'bg-studio-surface text-studio-text-dim'
                }`}
                title={effect.enabled ? dict.settingsFx.disable : dict.settingsFx.enable}
              >
                {effect.enabled ? '✓' : '○'}
              </button>
              <span className="text-sm">{EFFECT_ICONS[effect.name] || '🎛️'}</span>
              <span className="text-sm font-semibold text-studio-text flex-1">
                {dict.settingsFx.effects[effect.name as keyof typeof dict.settingsFx.effects] || EFFECT_LABELS[effect.name] || effect.display_name}
              </span>
              <span className={`text-[10px] px-2 py-0.5 rounded ${
                effect.enabled ? 'bg-green-900/30 text-green-400' : 'bg-studio-surface text-studio-text-dim'
              }`}>
                {effect.enabled ? 'ON' : 'OFF'}
              </span>
              {/* Reset individual button */}
              <button
                onClick={() => resetEffect(index)}
                className="text-studio-text-dim hover:text-studio-warning transition-colors px-1"
                title={t(dict.settingsFx.resetTooltip, { name: dict.settingsFx.effects[effect.name as keyof typeof dict.settingsFx.effects] || EFFECT_LABELS[effect.name] || effect.display_name })}
              >
                ↺
              </button>
              {/* Move buttons */}
              <button
                onClick={() => moveEffect(index, 'up')}
                disabled={index === 0}
                className="text-studio-text-dim hover:text-studio-text disabled:opacity-30 px-1"
                title={dict.settingsFx.moveUp}
              >
                ▲
              </button>
              <button
                onClick={() => moveEffect(index, 'down')}
                disabled={index === effects.length - 1}
                className="text-studio-text-dim hover:text-studio-text disabled:opacity-30 px-1"
                title={dict.settingsFx.moveDown}
              >
                ▼
              </button>
            </div>

            {/* Effect parameters */}
            <div className="px-3 py-2 space-y-2">
              {effect.name === 'gain' && (
                <SliderParam
                  label={dict.settingsFx.params.gainDb}
                  value={effect.params.gain_db as number}
                  min={-20}
                  max={20}
                  step={0.5}
                  unit="dB"
                  onChange={(v) => updateParam(index, 'gain_db', v)}
                />
              )}

              {effect.name === 'graphic_eq' && (
                <div>
                  <div className="text-[10px] text-studio-text-dim mb-1">{dict.settingsFx.eq10Band}</div>
                  <div className="flex gap-1 items-end h-24">
                    {Object.entries(effect.params.bands as Record<string, number>).map(([freq, gain]) => (
                      <div key={freq} className="flex-1 flex flex-col items-center gap-0.5">
                        <div className="relative w-full h-16 bg-studio-bg rounded-sm overflow-hidden">
                          <div
                            className="absolute bottom-0 left-0 right-0 bg-studio-accent/60 transition-all"
                            style={{
                              height: `${((gain as number) + 12) / 24 * 100}%`,
                            }}
                          />
                          <input
                            type="range"
                            min={-12}
                            max={12}
                            step={0.5}
                            value={gain as number}
                            onChange={(e) => updateEqBand(freq, parseFloat(e.target.value))}
                            className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
                            style={{ WebkitAppearance: 'slider-vertical' as any, appearance: 'slider-vertical' as any, writingMode: 'bt-lr' as any }}
                          />
                        </div>
                        <span className="text-[8px] text-studio-text-dim">{freq.replace('000', 'k')}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {effect.name === 'compressor' && (
                <div className="space-y-1.5">
                  <SliderParam
                    label={dict.settingsFx.params.threshold}
                    value={effect.params.threshold_db as number}
                    min={-60}
                    max={0}
                    step={1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'threshold_db', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.ratio}
                    value={effect.params.ratio as number}
                    min={1}
                    max={20}
                    step={0.5}
                    unit=":1"
                    onChange={(v) => updateParam(index, 'ratio', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.attack}
                    value={effect.params.attack_ms as number}
                    min={0.1}
                    max={100}
                    step={0.1}
                    unit="ms"
                    onChange={(v) => updateParam(index, 'attack_ms', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.release}
                    value={effect.params.release_ms as number}
                    min={10}
                    max={1000}
                    step={10}
                    unit="ms"
                    onChange={(v) => updateParam(index, 'release_ms', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.makeupGain}
                    value={effect.params.makeup_gain_db as number}
                    min={0}
                    max={20}
                    step={0.5}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'makeup_gain_db', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.knee}
                    value={effect.params.knee_db as number}
                    min={0}
                    max={12}
                    step={1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'knee_db', v)}
                  />
                </div>
              )}

              {effect.name === 'autoamp' && (
                <div className="space-y-1.5">
                  <SliderParam
                    label={dict.settingsFx.params.targetRms}
                    value={effect.params.target_rms_db as number}
                    min={-30}
                    max={0}
                    step={1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'target_rms_db', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.attack}
                    value={effect.params.attack_ms as number}
                    min={10}
                    max={5000}
                    step={50}
                    unit="ms"
                    onChange={(v) => updateParam(index, 'attack_ms', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.release}
                    value={effect.params.release_ms as number}
                    min={100}
                    max={10000}
                    step={100}
                    unit="ms"
                    onChange={(v) => updateParam(index, 'release_ms', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.maxGain}
                    value={effect.params.max_gain_db as number}
                    min={0}
                    max={24}
                    step={1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'max_gain_db', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.minGain}
                    value={effect.params.min_gain_db as number}
                    min={-24}
                    max={0}
                    step={1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'min_gain_db', v)}
                  />
                </div>
              )}

              {effect.name === 'gap_killer' && (
                <div className="space-y-1.5">
                  <SliderParam
                    label={dict.settingsFx.params.startTrim}
                    value={effect.params.start_trim_ms as number}
                    min={0}
                    max={5000}
                    step={100}
                    unit="ms"
                    onChange={(v) => updateParam(index, 'start_trim_ms', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.endTrim}
                    value={effect.params.end_trim_ms as number}
                    min={0}
                    max={5000}
                    step={100}
                    unit="ms"
                    onChange={(v) => updateParam(index, 'end_trim_ms', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.threshold}
                    value={effect.params.threshold_db as number}
                    min={-80}
                    max={-20}
                    step={1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'threshold_db', v)}
                  />
                </div>
              )}

              {effect.name === 'multiband_compressor' && (
                <div className="space-y-1.5">
                  <SliderParam
                    label={dict.settingsFx.params.lowXover}
                    value={(effect.params.low_crossover_hz as number) ?? 250}
                    min={80}
                    max={800}
                    step={10}
                    unit="Hz"
                    onChange={(v) => updateParam(index, 'low_crossover_hz', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.highXover}
                    value={(effect.params.high_crossover_hz as number) ?? 3500}
                    min={1500}
                    max={10000}
                    step={100}
                    unit="Hz"
                    onChange={(v) => updateParam(index, 'high_crossover_hz', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.lowThresh}
                    value={(effect.params.low_threshold_db as number) ?? -16}
                    min={-40}
                    max={0}
                    step={1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'low_threshold_db', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.midThresh}
                    value={(effect.params.mid_threshold_db as number) ?? -14}
                    min={-40}
                    max={0}
                    step={1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'mid_threshold_db', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.highThresh}
                    value={(effect.params.high_threshold_db as number) ?? -15}
                    min={-40}
                    max={0}
                    step={1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'high_threshold_db', v)}
                  />
                  <SliderParam
                    label={dict.settingsFx.params.limiter}
                    value={(effect.params.limiter_ceiling_db as number) ?? -0.5}
                    min={-6}
                    max={0}
                    step={0.1}
                    unit="dB"
                    onChange={(v) => updateParam(index, 'limiter_ceiling_db', v)}
                  />
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Info text */}
      <div className="text-[10px] text-studio-text-dim text-center">
        {dict.settingsFx.orderHint}
      </div>

      {/* Reset confirmation dialog */}
      {showResetConfirm && (
        <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/60">
          <div className="bg-studio-surface border border-studio-border rounded-lg shadow-2xl p-6 w-[360px]">
            <h3 className="text-base font-semibold text-studio-text mb-2">{dict.settingsFx.resetConfirmTitle}</h3>
            <p className="text-sm text-studio-text-dim mb-6">
              {dict.settingsFx.resetConfirmBody}
            </p>
            <div className="flex justify-end gap-3">
              <button
                onClick={() => setShowResetConfirm(false)}
                className="px-4 py-2 text-sm text-studio-text-dim hover:text-studio-text transition-colors"
              >
                {dict.common.cancel}
              </button>
              <button
                onClick={() => {
                  setShowResetConfirm(false);
                  resetDefaults();
                }}
                className="px-4 py-2 text-sm bg-studio-warning/20 text-studio-warning rounded hover:bg-studio-warning/30 transition-colors"
              >
                {dict.settingsFx.resetYes}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ─── Slider Param Component ─────────────────────────────────────────────

function SliderParam({
  label,
  value,
  min,
  max,
  step,
  unit,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  onChange: (v: number) => void;
}) {
  const pct = ((value - min) / (max - min)) * 100;

  return (
    <div className="flex items-center gap-2">
      <span className="text-[11px] text-studio-text-dim w-20 shrink-0">{label}</span>
      <div className="flex-1 relative">
        <input
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(e) => onChange(parseFloat(e.target.value))}
          className="w-full h-1.5 bg-studio-bg rounded-full appearance-none cursor-pointer
            [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-3 [&::-webkit-slider-thumb]:h-3
            [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-studio-accent
            [&::-webkit-slider-thumb]:shadow-[0_0_6px_rgba(6,182,212,0.5)]
            [&::-webkit-slider-thumb]:cursor-pointer"
          style={{
            background: `linear-gradient(to right, #06B6D4 ${pct}%, #1a1d24 ${pct}%)`,
          }}
        />
      </div>
      <span className="text-[11px] text-studio-text-dim w-14 text-right font-mono">
        {value >= 0 ? '+' : ''}{value}{unit}
      </span>
    </div>
  );
}
