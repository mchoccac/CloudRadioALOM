'use client';

import { useState, useEffect, useCallback } from 'react';

// ─── Types ──────────────────────────────────────────────────────────────

interface TrackTag {
  id: string;
  name: string;
}

interface MusicTrack {
  id: string;
  filepath: string;
  filename: string;
  file_extension: string;
  file_size: number;
  artist: string;
  title: string;
  album: string;
  year: string;
  genre: string;
  duration: number;
  bitrate: number;
  sample_rate: number;
  channels: number;
  bpm: number;
  rating: number;
  language: string;
  gender: string;
  playcount: number;
  tags: TrackTag[];
  disabled: boolean;
  date_added: string;
  date_modified: string;
  hook_in?: number | null;
  hook_out?: number | null;
  cue_in_ms?: number;
  intro_ms?: number;
  mix_out_ms?: number;
  cue_out_ms?: number;
}

interface WaveformData {
  peaks: number[];
  duration: number;
  sample_rate: number;
}

// ─── Helpers ────────────────────────────────────────────────────────────

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

function formatDuration(seconds: number): string {
  if (seconds <= 0) return '0:00';
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${s.toString().padStart(2, '0')}`;
}

function formatDurationFull(seconds: number): string {
  if (seconds <= 0) return '0:00';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  if (h > 0) return `${h}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  return `${m}:${s.toString().padStart(2, '0')}`;
}

// ─── Props ──────────────────────────────────────────────────────────────

interface Props {
  track: MusicTrack;
  onClose: () => void;
  onSaved: () => void;
}

// ─── Component ──────────────────────────────────────────────────────────

export function HookEditorPanel({ track, onClose, onSaved }: Props) {
  // ─── State ─────────────────────────────────────────────────────────
  const [hookIn, setHookIn] = useState<string>(
    track.hook_in != null ? String(track.hook_in) : ''
  );
  const [hookOut, setHookOut] = useState<string>(
    track.hook_out != null ? String(track.hook_out) : ''
  );
  const [cueInSec, setCueInSec] = useState<string>(
    track.cue_in_ms && track.cue_in_ms > 0 ? (track.cue_in_ms / 1000).toFixed(2) : '0'
  );
  const [introSec, setIntroSec] = useState<string>(
    track.intro_ms && track.intro_ms > 0 ? (track.intro_ms / 1000).toFixed(2) : '0'
  );
  const [mixOutSec, setMixOutSec] = useState<string>(
    track.mix_out_ms != null && track.mix_out_ms >= 0 ? (track.mix_out_ms / 1000).toFixed(2) : ''
  );
  const [cueOutSec, setCueOutSec] = useState<string>(
    track.cue_out_ms != null && track.cue_out_ms >= 0 ? (track.cue_out_ms / 1000).toFixed(2) : ''
  );
  const [saving, setSaving] = useState(false);
  const [autoTrimming, setAutoTrimming] = useState(false);
  const [pflPlaying, setPflPlaying] = useState(false);
  const [pflAudio, setPflAudio] = useState<HTMLAudioElement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [waveform, setWaveform] = useState<WaveformData | null>(null);
  const [loadingWaveform, setLoadingWaveform] = useState(false);

  useEffect(() => {
    return () => {
      if (pflAudio) {
        pflAudio.pause();
        if (pflAudio.src.startsWith('blob:')) URL.revokeObjectURL(pflAudio.src);
      }
    };
  }, [pflAudio]);

  // ─── Validation ────────────────────────────────────────────────────

  const hookInNum = hookIn === '' ? null : parseFloat(hookIn);
  const hookOutNum = hookOut === '' ? null : parseFloat(hookOut);

  const validationErrors = useCallback((): string | null => {
    if (hookIn === '' && hookOut === '') return null; // Both empty = valid (will clear hooks)

    if (hookIn !== '') {
      if (isNaN(hookInNum!) || hookInNum! < 0) return 'hook_in debe ser ≥ 0';
      if (hookInNum! > track.duration) return 'hook_in no puede exceder la duración total';
    }

    if (hookOut !== '') {
      if (isNaN(hookOutNum!) || hookOutNum! < 0) return 'hook_out debe ser ≥ 0';
      if (hookOutNum! > track.duration) return 'hook_out no puede exceder la duración total';
    }

    if (hookIn !== '' && hookOut !== '') {
      if (hookInNum! >= hookOutNum!) return 'hook_in debe ser menor que hook_out';
    }

    return null;
  }, [hookIn, hookOut, hookInNum, hookOutNum, track.duration]);

  const validationError = validationErrors();

  // ─── Fetch waveform ────────────────────────────────────────────────

  useEffect(() => {
    let cancelled = false;
    setLoadingWaveform(true);

    fetch(`${API_BASE}/api/library/tracks/${track.id}/waveform`)
      .then(res => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data: WaveformData) => {
        if (!cancelled) {
          setWaveform(data);
          setLoadingWaveform(false);
        }
      })
      .catch(() => {
        if (!cancelled) setLoadingWaveform(false);
      });

    return () => { cancelled = true; };
  }, [track.id]);

  // ─── Save handler ──────────────────────────────────────────────────

  const handleSave = async () => {
    if (validationError) return;

    setSaving(true);
    setError(null);

    try {
      const payload: Record<string, unknown> = {};

      if (hookIn === '') {
        payload.hook_in = null;
      } else {
        payload.hook_in = hookInNum;
      }

      if (hookOut === '') {
        payload.hook_out = null;
      } else {
        payload.hook_out = hookOutNum;
      }

      payload.cue_in_ms = cueInSec !== '' ? Math.max(0, Math.round(parseFloat(cueInSec) * 1000)) : 0;
      payload.intro_ms = introSec !== '' ? Math.max(0, Math.round(parseFloat(introSec) * 1000)) : 0;
      payload.mix_out_ms = mixOutSec !== '' ? Math.max(0, Math.round(parseFloat(mixOutSec) * 1000)) : -1;
      payload.cue_out_ms = cueOutSec !== '' ? Math.max(0, Math.round(parseFloat(cueOutSec) * 1000)) : -1;

      const res = await fetch(`${API_BASE}/api/library/tracks/${track.id}`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${localStorage.getItem('alom_access_token')}`
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `HTTP ${res.status}`);
      }

      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error desconocido al guardar');
    } finally {
      setSaving(false);
    }
  };

  // ─── Reset to defaults ─────────────────────────────────────────────

  const handleReset = () => {
    setHookIn('');
    setHookOut('');
    setCueInSec('0');
    setIntroSec('0');
    setMixOutSec('');
    setCueOutSec('');
  };

  const handleAutoTrim = async () => {
    setAutoTrimming(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/library/tracks/${track.id}/auto-trim`, {
        method: 'POST',
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const updated = await res.json();
      setCueInSec(((updated.cue_in_ms || 0) / 1000).toFixed(2));
      if (updated.cue_out_ms >= 0) {
        setCueOutSec((updated.cue_out_ms / 1000).toFixed(2));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Auto-trim failed');
    } finally {
      setAutoTrimming(false);
    }
  };

  const handleTogglePfl = async () => {
    if (pflPlaying && pflAudio) {
      pflAudio.pause();
      setPflPlaying(false);
      return;
    }
    try {
      const res = await fetch(`${API_BASE}/api/library/tracks/${track.id}/pfl`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      if (cueInSec && parseFloat(cueInSec) > 0) {
        audio.currentTime = parseFloat(cueInSec);
      }
      audio.onended = () => setPflPlaying(false);
      await audio.play();
      setPflAudio(audio);
      setPflPlaying(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'PFL playback failed');
    }
  };

  // ─── Waveform preview helpers ──────────────────────────────────────

  const defaultHookIn = track.duration / 3; // Primer tercio
  const previewHookIn = hookInNum ?? defaultHookIn;
  const previewHookOut = hookOutNum ?? (hookInNum != null ? hookInNum + 10 : defaultHookIn + 10);

  const clampToDuration = (val: number) => Math.max(0, Math.min(val, track.duration));

  // ─── Render ────────────────────────────────────────────────────────

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/60 p-4">
      <div className="bg-studio-surface border border-studio-border rounded-lg shadow-2xl w-full max-w-lg flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-studio-border">
          <div className="flex items-center gap-3">
            <span className="text-xl">🎯</span>
            <div>
              <h3 className="text-sm font-semibold text-white">Hook Editor</h3>
              <p className="text-[10px] text-studio-text-dim">
                Editar puntos de gancho para teasers automáticos
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-studio-text-dim hover:text-white transition-colors p-1 rounded hover:bg-studio-surface-2"
            title="Cerrar"
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M18 6L6 18M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Track Info */}
        <div className="px-5 py-3 bg-studio-surface-2/50 border-b border-studio-border">
          <div className="flex items-center gap-4 text-xs">
            <div className="flex-1 min-w-0">
              <div className="text-studio-text font-medium truncate">
                {track.title || track.filename}
              </div>
              <div className="text-studio-text-dim truncate mt-0.5">
                {track.artist || '—'} • {track.album || '—'}
              </div>
            </div>
            <div className="text-right shrink-0">
              <div className="text-studio-text-dim">Duración</div>
              <div className="text-studio-accent font-mono font-medium">
                {formatDurationFull(track.duration)}
              </div>
            </div>
          </div>
        </div>

        {/* Waveform Preview */}
        <div className="px-5 py-3 border-b border-studio-border">
          <div className="text-[10px] text-studio-text-dim mb-2 uppercase tracking-wider font-semibold">
            Vista previa del gancho
          </div>
          <div className="relative h-12 bg-studio-bg rounded overflow-hidden">
            {/* Waveform bars or solid bar */}
            {loadingWaveform ? (
              <div className="absolute inset-0 flex items-center justify-center">
                <div className="w-4 h-4 border-2 border-studio-accent/30 border-t-studio-accent rounded-full animate-spin" />
              </div>
            ) : waveform && waveform.peaks && waveform.peaks.length > 0 ? (
              <div className="absolute inset-0 flex items-end gap-[1px] px-1 py-1">
                {waveform.peaks.map((peak, i) => {
                  const height = Math.max(2, Math.abs(peak) * 100);
                  return (
                    <div
                      key={i}
                      className="flex-1 rounded-t"
                      style={{
                        height: `${Math.min(height, 100)}%`,
                        background: 'linear-gradient(to top, rgba(6,182,212,0.3), rgba(6,182,212,0.6))',
                      }}
                    />
                  );
                })}
              </div>
            ) : (
              <div className="absolute inset-0 flex items-center">
                <div className="w-full h-3 bg-studio-surface-2 rounded" />
              </div>
            )}

            {/* Hook markers */}
            {track.duration > 0 && (
              <>
                {/* hook_in marker */}
                {hookIn !== '' && hookInNum != null && (
                  <div
                    className="absolute top-0 bottom-0 w-0.5 bg-green-400 z-10 shadow-[0_0_6px_rgba(74,222,128,0.6)]"
                    style={{
                      left: `${(clampToDuration(hookInNum) / track.duration) * 100}%`,
                    }}
                    title={`hook_in: ${formatDuration(hookInNum)}`}
                  />
                )}
                {/* hook_out marker */}
                {hookOut !== '' && hookOutNum != null && (
                  <div
                    className="absolute top-0 bottom-0 w-0.5 bg-red-400 z-10 shadow-[0_0_6px_rgba(248,113,113,0.6)]"
                    style={{
                      left: `${(clampToDuration(hookOutNum) / track.duration) * 100}%`,
                    }}
                    title={`hook_out: ${formatDuration(hookOutNum)}`}
                  />
                )}
                {/* Default region highlight (when no hooks set) */}
                {hookIn === '' && hookOut === '' && (
                  <div
                    className="absolute top-0 bottom-0 bg-studio-accent/10 border-l border-r border-studio-accent/30"
                    style={{
                      left: `${(defaultHookIn / track.duration) * 100}%`,
                      width: `${(10 / track.duration) * 100}%`,
                    }}
                  />
                )}
              </>
            )}
          </div>

          {/* Time labels under waveform */}
          <div className="flex justify-between text-[9px] text-studio-text-dim mt-1">
            <span>0:00</span>
            <span>{formatDurationFull(track.duration)}</span>
          </div>
        </div>

        {/* Form */}
        <div className="px-5 py-4 space-y-4 flex-1 overflow-y-auto">
          {/* hook_in */}
          <div>
            <label className="block text-xs font-medium text-studio-text mb-1.5">
              <span className="inline-block w-2 h-2 rounded-full bg-green-400 mr-1.5" />
              hook_in — Inicio del gancho (segundos)
            </label>
            <input
              type="number"
              step="0.1"
              min={0}
              max={track.duration}
              value={hookIn}
              onChange={(e) => setHookIn(e.target.value)}
              placeholder={`Ej: ${defaultHookIn.toFixed(1)} (por defecto: primer tercio)`}
              className="w-full px-3 py-2 text-sm rounded bg-studio-bg border border-studio-border
                         text-studio-text placeholder-studio-text-dim/40
                         focus:outline-none focus:border-studio-accent focus:ring-1 focus:ring-studio-accent/30
                         [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
            />
            {hookIn !== '' && hookInNum != null && !isNaN(hookInNum) && (
              <p className="text-[10px] text-studio-text-dim mt-1">
                Posición: {formatDuration(hookInNum)} / {formatDurationFull(track.duration)}
              </p>
            )}
          </div>

          {/* hook_out */}
          <div>
            <label className="block text-xs font-medium text-studio-text mb-1.5">
              <span className="inline-block w-2 h-2 rounded-full bg-red-400 mr-1.5" />
              hook_out — Final del gancho (segundos)
            </label>
            <input
              type="number"
              step="0.1"
              min={0}
              max={track.duration}
              value={hookOut}
              onChange={(e) => setHookOut(e.target.value)}
              placeholder={`Ej: ${(defaultHookIn + 10).toFixed(1)} (por defecto: +10s)`}
              className="w-full px-3 py-2 text-sm rounded bg-studio-bg border border-studio-border
                         text-studio-text placeholder-studio-text-dim/40
                         focus:outline-none focus:border-studio-accent focus:ring-1 focus:ring-studio-accent/30
                         [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
            />
            {hookOut !== '' && hookOutNum != null && !isNaN(hookOutNum) && (
              <p className="text-[10px] text-studio-text-dim mt-1">
                Posición: {formatDuration(hookOutNum)} / {formatDurationFull(track.duration)}
              </p>
            )}
          </div>

          {/* Cue Points (Cue In, Intro, Mix Out, Cue Out) */}
          <div className="pt-2 border-t border-studio-border/60">
            <div className="flex items-center justify-between mb-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-studio-text-dim">
                Cue Points (segundos)
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleTogglePfl}
                  className={`text-[11px] px-2.5 py-1 rounded border transition-colors ${
                    pflPlaying
                      ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                      : 'bg-studio-surface-2 text-studio-text hover:text-white border-studio-border'
                  }`}
                >
                  {pflPlaying ? '⏹ Detener PFL' : '🎧 PFL'}
                </button>
                <button
                  type="button"
                  onClick={handleAutoTrim}
                  disabled={autoTrimming}
                  className="text-[11px] px-2.5 py-1 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 hover:bg-cyan-500/25 disabled:opacity-50"
                >
                  {autoTrimming ? 'Analizando...' : '✂️ Auto-Trim'}
                </button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-[11px] text-studio-text-dim mb-1">Cue In (s)</label>
                <input
                  type="number"
                  step="0.1"
                  min={0}
                  max={track.duration}
                  value={cueInSec}
                  onChange={(e) => setCueInSec(e.target.value)}
                  className="w-full px-2.5 py-1.5 text-xs rounded bg-studio-bg border border-studio-border text-studio-text"
                />
              </div>
              <div>
                <label className="block text-[11px] text-studio-text-dim mb-1">Intro (s)</label>
                <input
                  type="number"
                  step="0.1"
                  min={0}
                  max={track.duration}
                  value={introSec}
                  onChange={(e) => setIntroSec(e.target.value)}
                  className="w-full px-2.5 py-1.5 text-xs rounded bg-studio-bg border border-studio-border text-studio-text"
                />
              </div>
              <div>
                <label className="block text-[11px] text-studio-text-dim mb-1">Mix Out (s)</label>
                <input
                  type="number"
                  step="0.1"
                  min={0}
                  max={track.duration}
                  value={mixOutSec}
                  onChange={(e) => setMixOutSec(e.target.value)}
                  placeholder="Opcional"
                  className="w-full px-2.5 py-1.5 text-xs rounded bg-studio-bg border border-studio-border text-studio-text"
                />
              </div>
              <div>
                <label className="block text-[11px] text-studio-text-dim mb-1">Cue Out (s)</label>
                <input
                  type="number"
                  step="0.1"
                  min={0}
                  max={track.duration}
                  value={cueOutSec}
                  onChange={(e) => setCueOutSec(e.target.value)}
                  placeholder="Opcional"
                  className="w-full px-2.5 py-1.5 text-xs rounded bg-studio-bg border border-studio-border text-studio-text"
                />
              </div>
            </div>
          </div>

          {/* Validation error */}
          {validationError && (
            <div className="flex items-center gap-2 px-3 py-2 rounded bg-red-400/10 border border-red-400/20">
              <span className="text-red-400 text-xs">⚠️</span>
              <span className="text-red-400 text-xs">{validationError}</span>
            </div>
          )}

          {/* Server error */}
          {error && (
            <div className="flex items-center gap-2 px-3 py-2 rounded bg-red-400/10 border border-red-400/20">
              <span className="text-red-400 text-xs">❌</span>
              <span className="text-red-400 text-xs">{error}</span>
            </div>
          )}

          {/* Info hint */}
          <div className="text-[10px] text-studio-text-dim leading-relaxed bg-studio-surface-2/50 rounded p-2.5">
            <strong className="text-studio-text">💡 Sugerencia:</strong> El gancho ideal suele ser el estribillo o la parte más reconocible de la canción.
            {hookIn === '' && hookOut === '' && (
              <span> Si no se define, el sistema usará <strong className="text-studio-accent">10 segundos desde el primer tercio</strong> de la canción.</span>
            )}
          </div>
        </div>

        {/* Footer Actions */}
        <div className="flex items-center justify-between px-5 py-3 border-t border-studio-border bg-studio-surface-2/30">
          <button
            onClick={handleReset}
            className="text-xs px-3 py-1.5 rounded text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2 transition-colors"
            title="Restablecer valores por defecto (sin hook personalizado)"
          >
            🔄 Restablecer
          </button>
          <div className="flex items-center gap-2">
            <button
              onClick={onClose}
              className="text-xs px-4 py-1.5 rounded text-studio-text-dim hover:text-white transition-colors"
            >
              Cancelar
            </button>
            <button
              onClick={handleSave}
              disabled={saving || validationError != null}
              className={`text-xs px-4 py-1.5 rounded font-medium transition-all ${
                saving || validationError
                  ? 'bg-studio-accent/30 text-studio-accent/60 cursor-not-allowed'
                  : 'bg-studio-accent text-white hover:bg-studio-accent/80'
              }`}
            >
              {saving ? (
                <span className="flex items-center gap-1.5">
                  <div className="w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                  Guardando...
                </span>
              ) : (
                '💾 Guardar'
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
